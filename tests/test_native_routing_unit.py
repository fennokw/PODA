"""Dependency-free regressions for local request routing and retry classification."""
import unittest
from poda_app.agent.native_routing import launcher_request,launcher_app_name,app_name_matches,preflight_failure,project_launcher_name,project_folder_matches,background_requested

class NativeRoutingTests(unittest.TestCase):
    def test_user_launch_wording(self):
        path="~/Desktop/VJ Studio/Start-Mac.command"
        for prefix in ("Open up VJ Studio in ","Open VJ Studio using ","Please launch VJ Studio via ","Start VJ Studio from "):
            for literal in (path,'"'+path+'"'):
                with self.subTest(prefix=prefix,literal=literal):
                    request=prefix+literal+" and click into the rehearsal venue"
                    self.assertEqual(launcher_request(request),path)
                    self.assertEqual(launcher_app_name(request),"VJ Studio")

    def test_named_project_launcher(self):
        text="Ok. Open up VJ Studio using the .command file in my file and go to the rehearsal venue"
        self.assertEqual(project_launcher_name(text),"VJ Studio")
        self.assertEqual(launcher_app_name(text),"VJ Studio")
        self.assertTrue(project_folder_matches("VJ Studio","VJ-Studio-main"))
        self.assertFalse(project_folder_matches("VJ Studio","PODA-main"))
        self.assertFalse(project_launcher_name("Explain how to open VJ Studio using the .command file"))
        self.assertEqual(launcher_request("Ok. Open VJ Studio in ~/Projects/VJ Studio/Start-Mac.command"),"~/Projects/VJ Studio/Start-Mac.command")

    def test_command_file_without_dot_routes_to_native(self):
        text="Open up VJ Studio using the command file in the folder for VJ Studio and then navigate to the Delts Lighting Venue and click into it and describe to me what you see."
        self.assertEqual(project_launcher_name(text),"VJ Studio")
        self.assertEqual(launcher_app_name(text),"VJ Studio")
        self.assertFalse(project_launcher_name("Explain how to open VJ Studio using the command file"))

    def test_explicit_background_policy(self):
        for text in ("Do this in the background. Just play a song on it in the background",
                     "Open VirtualDJ and play a song without stealing my focus",
                     "Background-only control"):
            self.assertTrue(background_requested(text))
        self.assertFalse(background_requested("Change the background color"))

    def test_literal_only(self):
        path="~/Desktop/VJ Studio/Start-Mac.command"
        self.assertIsNone(launcher_request("Open https://example.org/Start-Mac.command"))
        self.assertIsNone(launcher_request("Explain how to open "+path))
        self.assertIsNone(launcher_request("Open "+path+" then open /tmp/Other.command"))
        self.assertEqual(launcher_app_name("Open "+path),"")

    def test_application_aliases(self):
        app={"name":"VirtualDJ","bundle":"com.example.virtualdj"}
        for name in ("VirtualDJ","Virtual DJ","virtual-dj","virtual.dj"):
            self.assertTrue(app_name_matches("Open up "+name+" and play a song",app))
        self.assertFalse(app_name_matches("Open up VirtualDJExtra",app))
        self.assertTrue(app_name_matches("Open Ableton Live",{"name":"Ableton Live 12 Suite"}))
        self.assertFalse(app_name_matches("Open PODA",{"name":"PODA","bundle":"com.fennokw.poda"}))

    def test_only_explicit_no_input_is_recoverable(self):
        for code in ("geometry","stale","busy","occluded"):
            self.assertEqual(preflight_failure("HTTPException: 409: NO_INPUT_RETRY:"+code+": No input sent."),code)
        self.assertIsNone(preflight_failure("First click sent; second click cancelled."))
        self.assertIsNone(preflight_failure("Native helper timed out."))

    def test_contextual_app_targets(self):
        from poda_app.agent.native_routing import contextual_app_matches, explicit_launch_target
        vdj={"name":"VirtualDJ","bundle":"com.atomixproductions.virtualdj","pid":47559}
        phrase={"name":"PHRASE","bundle":"com.example.phrase","pid":47735}
        apps=[vdj,phrase]
        follow="Perfect. Now quickly find another song at the same bpm and then cue it up and drop it in to mix the two songs into a different track. Then press play when the current track is on one of the ends of a phrase (on the beat grid)"
        self.assertEqual(contextual_app_matches(follow,apps),[])
        self.assertEqual(contextual_app_matches("Play a song in VirtualDJ using its local library.",apps),[vdj])
        self.assertEqual(contextual_app_matches(follow+" in VirtualDJ",apps),[vdj])
        self.assertEqual(contextual_app_matches(follow+" in VirtualDJ 47559",apps),[vdj])
        self.assertEqual(contextual_app_matches("Open PHRASE and inspect it",apps),[phrase])
        self.assertEqual(explicit_launch_target("Ok open up VJ Studio and navigate to the Delts Venue"),"VJ Studio")
        self.assertEqual(contextual_app_matches("Open VJ Studio and press play",apps),[])

    def test_launcher_clarification_keeps_original_objective(self):
        from poda_app.agent.native_routing import resolve_followup
        original="Open up VJ Studio and go into the Delts Venue. After doing so, navigate to the lighting automation page and turn simulation mode on."
        clarification="You can open it up via a command file in the VJ Studio File. Then press play."
        next_turn="Just look in the VJ Studio folder and there is only one .command file that I need you to execute that clearly starts the program. Then follow my instructions."
        for request,prior in ((clarification,[original]),(next_turn,[clarification,original]),("Try again",["Yes you ARE ALLOWED TO RUN IT. NOW RUN IT AND DO WHAT I SAID",next_turn,clarification,original])):
            resolved=resolve_followup(request,prior)
            self.assertEqual(project_launcher_name(resolved),"VJ Studio")
            self.assertIn("Delts Venue",resolved)
            self.assertIn("simulation mode",resolved)
        self.assertEqual(resolve_followup("Open VirtualDJ and play a song",[original]),"Open VirtualDJ and play a song")

    def test_visual_proposal_validation(self):
        from poda_app.agent.native_routing import parse_visual_proposal
        self.assertEqual(parse_visual_proposal('{"action":"done","reason":"visible"}')["action"],"done")
        self.assertEqual(parse_visual_proposal('```json\n{"action":"click","x":0.5,"y":0.5}\n```')["action"],"click")
        for bad in ('not JSON','[]','{"action":"run_python"}','prefix {"action":"click"}'):
            with self.assertRaises(ValueError): parse_visual_proposal(bad)

if __name__=="__main__":
    unittest.main()
