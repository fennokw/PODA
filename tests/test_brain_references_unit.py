import sqlite3,unittest
from poda_app.brain import references

class ReferenceTests(unittest.TestCase):
    def test_only_current_enabled_sources(self):
        db=sqlite3.connect(":memory:")
        db.execute("CREATE TABLE user_skill_library(id,name,category,body,enabled,created_at)")
        db.executemany("INSERT INTO user_skill_library VALUES(?,?,?,?,?,?)",
                       [("a","Debug","coding","evidence",1,"2026"),("b","Debug","coding","disabled",0,"2026")])
        db.execute("CREATE TABLE settings(key,value,updated_at)")
        db.execute("INSERT INTO settings VALUES('imported_user_profile','profile','2026')")
        self.assertEqual([x["id"] for x in references.collect(db,"debug repository",None)],["a","setting:imported_user_profile"])
        db.execute("DELETE FROM user_skill_library WHERE id='a'")
        self.assertEqual([x["id"] for x in references.collect(db,"debug repository",None)],["setting:imported_user_profile"])
