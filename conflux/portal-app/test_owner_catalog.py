import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import owner_catalog as c
class CatalogTests(unittest.TestCase):
    def fixture(self,kind="git"):
        e=dict(id="sample",name="Sample",group="Games",purpose="Fixture",status="Verified fixture",target="Linux",dependencies=["Python"],instructions="Read guide",kind=kind,repo="owner/example",commit="a"*40)
        if kind=="git":e.update(branch="install/sample",readme="README.md")
        else:e.update(path="apk/sample.apk",filename="sample.apk",sha256="a"*64,bytes=1)
        return dict(schema=c.SCHEMA,entries=[e])
    def test_private_config_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/"source"; dest=Path(d)/"catalog";source.write_text(json.dumps(self.fixture()))
            self.assertEqual(c.install_manifest(source,dest),1)
            self.assertEqual(c.load(dest)["sample"]["name"],"Sample")
            self.assertEqual(c.install_manifest(source,dest),1)
            dest.chmod(0o644)
            with self.assertRaises(c.CatalogError):c.load(dest)
    def test_reject_urls_and_escape(self):
        for field,value in [("repo","https://evil.invalid/x"),("commit","main"),("id","../x"),("readme","../../file")]:
            f=self.fixture();f["entries"][0][field]=value
            with self.assertRaises(c.CatalogError):c.validate(f)
    def test_verified_file_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);e=c.validate(self.fixture("file"))["sample"]
            e["sha256"]="2d711642b726b04401627ca9fbac32f5c8530fb1903cc4db02258717921a4881"
            with patch.object(c,"download_root",return_value=root),patch.object(c.shutil,"which",return_value="/bin/tool"):
                def mock(args,timeout=900,output=None):
                    if output is None:return "true"
                    output.write(b"x")
                with patch.object(c,"run",side_effect=mock):
                    result=c._prepare(e);self.assertTrue(c.local_verify(e,Path(result)))
                    self.assertEqual(c._prepare(e),result)
                    (Path(result)/"sample.apk").write_bytes(b"y")
                    with self.assertRaises(c.CatalogError):c._prepare(e)
                    self.assertEqual((Path(result)/"sample.apk").read_bytes(),b"y")
    def test_public_view_excludes_private_repo(self):
        e=c.validate(self.fixture())
        with patch.object(c,"load",return_value=e):
            item=c.public_entries()["entries"][0]
            self.assertNotIn("repo",item);self.assertNotIn("commit",item)
if __name__=="__main__":unittest.main()
