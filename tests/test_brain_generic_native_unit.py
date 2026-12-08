import unittest
from poda_app.agent.native_routing import needs_visual_refinement

class GenericNativeTests(unittest.TestCase):
    def test_refinement_is_capability_based(self):
        p={"action":"click","x":.5,"y":.6,"refine":True}
        self.assertTrue(needs_visual_refinement(p,[]))
        self.assertFalse(needs_visual_refinement({**p,"target_id":0},[]))
        self.assertFalse(needs_visual_refinement({**p,"action":"done"},[]))
        self.assertFalse(needs_visual_refinement({**p,"refine":False},[{"action":"click","x":.51,"y":.6,"changed":False}]))
        self.assertFalse(needs_visual_refinement(p,[{"action":"click","x":.51,"y":.6,"changed":False}]))
        self.assertTrue(needs_visual_refinement(p,[{"action":"click","x":.2,"y":.6,"changed":False}]))
        self.assertFalse(needs_visual_refinement({**p,"refine":False},[{"action":"click","x":.51,"y":.6,"changed":True}]))
