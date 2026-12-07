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

if __name__=="__main__":
    unittest.main()
