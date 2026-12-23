"""Offline regression of case packet section selection and scenario boundaries."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import decision, documents, insights, planning
from app.config import REPOSITORY_ROOT
from app.consultant import ConsultantAgent
from app.reasoning_contracts import Strategy
from tests.test_reasoning import strategy, candidate


class CustomerSources(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory(dir=REPOSITORY_ROOT, prefix=".test-"))
        self.enterContext(patch.object(documents, "ROOT", Path(tmp)))
        self.ws = documents.create_workspace()
        self.spec = documents.Retrieval(capability="document", customer_evidence=True,
                                       query=planning.CUSTOMER_QUERY, limit=5)

    def test_packet_appendices_and_false_positives(self):
        pages = {
            4: "Rules and Scoring Instructions. Interview teams. If you sign up alone, we will place you on a team.",
            7: "Finance's Estimates. Cost to build $2.4M. Demand forecast.",
            8: "Appendix D Data Tables. Survey responses. I cannot predict my bill. Table D3. Engineering costs.",
            9: "Table D5. Agent pull requests in a week. Per team per week. Slow fixes.",
            10: "Appendix E Interviews. Simulated. Pat: A broken empty state. Lee: A crash.",
            11: "Appendix E, continued. I need better export controls.",
            12: "Appendix E, continued. My alerts are confusing.",
            13: "Interview guidance. A feature that fails its pilot is shelved. Payoffs are added ARR.",
        }
        with patch("app.documents.extract", return_value=[(p,0,b) for p,b in pages.items()]):
            documents.upload(self.ws, "packet.pdf", b"%PDF-1.7 fixture")
        result = documents.retrieve(self.ws, self.spec)
        self.assertEqual({p.page for p in result.findings}, {8,10,11,12})
        self.assertTrue(all(p.simulated and p.evidence == pages[p.page] for p in result.findings))
        spec = insights.Insights(capability="customer_insights", document_task="t4")
        themes = insights.analyze(self.ws, spec, result.findings)
        self.assertFalse(themes.themes)
        topics = {t.topic for t in themes.simulated_themes}
        self.assertEqual(topics, {"Reliability","Export","Notifications","Pricing"})
        for theme in themes.simulated_themes:
            for c in theme.evidence:
                self.assertIn(c.excerpt, pages[c.page])
                self.assertNotIn("Engineering costs", c.excerpt)
                self.assertTrue(c.reference.endswith(f":{c.page}:0"))
                self.assertEqual(c.source,"packet.pdf")
        self.assertTrue(documents.retrieve(self.ws,self.spec).cache_hit)

    def test_feedback_filename_and_workspace_isolation(self):
        documents.upload(self.ws,"support_tickets.md", b"Export is slow.")
        documents.upload(self.ws,"rules.md", b"Competition instructions. Feedback on team registration.")
        result = documents.retrieve(self.ws,self.spec)
        self.assertEqual([p.document for p in result.findings],["support_tickets.md"])
        self.assertFalse(documents.retrieve(documents.create_workspace(),self.spec).findings)

    def test_no_fallback_theme_for_misdirected_chunks(self):
        texts = ["If you sign up alone, we will place you on a team.",
                 "A feature that fails its pilot is shelved, so it does not pay its launch cost.",
                 "Payoffs are added ARR measured two years after launch.",
                 "It must cost $3.0M or less to build and launch.",
                 "Table D5. Agent pull requests in a week at the average team."]
        passages = [documents.Passage(document="case.pdf",sha256="x",page=4,chunk_id=str(i),
                                      evidence=text,simulated=True) for i,text in enumerate(texts)]
        result = insights.classify(insights.Insights(capability="customer_insights",document_task="t4"),passages)
        self.assertFalse(result.themes or result.simulated_themes)
        self.assertEqual(len(result.excluded),len(texts))

    def test_no_support_for_assumptions_testimony_or_model_claims(self):
        for detail in ["Assume build cost $1 and launch cost $2.",
                       "AI-generated build cost $1 and launch cost $2.",
                       "Interview testimony about build cost $1 and launch cost $2."]:
            evidence = {"t1.source0":decision.Evidence(task_id="t1",kind="simulation",detail=detail)}
            for name in ("build","value"):
                evidence["t1."+name]=decision.Evidence(task_id="t1",kind="simulation",detail=name,
                                                       metric=name,value=1,sources=["t1.source0"])
            pool=decision.Catalog(workflow_id="example",version=1,gaps=[],evidence=evidence).for_simulation()
            self.assertEqual(pool.scenario_support,[])
            with self.assertRaises(ValueError):
                ConsultantAgent.comparison(Strategy.model_validate_json(strategy(candidate("Option","t1.build")).text),pool)
