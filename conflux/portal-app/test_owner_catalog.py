import json
import base64
import hashlib
import os
import tempfile
import unittest
import threading
from http.server import ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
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
                    if output is None:return json.dumps({"encoding":"base64","size":1,"content":"eA=="}) if "contents/" in args[2] else "true"
                    output.write(b"x")
                with patch.object(c,"run",side_effect=mock):
                    result=c._prepare(e);self.assertTrue(c.local_verify(e,Path(result)))
                    self.assertEqual(c._prepare(e),result)
                    (Path(result)/"sample.apk").write_bytes(b"y")
                    with self.assertRaises(c.CatalogError):c._prepare(e)
                    self.assertEqual((Path(result)/"sample.apk").read_bytes(),b"y")
    def test_public_view_excludes_private_repo(self):
        e=c.validate(self.fixture())
        with patch.object(c,"load",return_value=e),patch.object(c,"progress",return_value={}),patch.object(c,"setup_status",return_value={"tools_ready":True,"github_authorized":True}):
            item=c.public_entries()["entries"][0]
            self.assertNotIn("repo",item);self.assertNotIn("commit",item)
    def test_binary_guide_and_durable_completion(self):
        e=c.validate(self.fixture("file"))["sample"]
        e["sha256"]="2d711642b726b04401627ca9fbac32f5c8530fb1903cc4db02258717921a4881"
        with tempfile.TemporaryDirectory() as d, patch.object(c,"load",return_value={"sample":e}), patch.object(c,"download_root",return_value=Path(d)/"packages"):
            self.assertIn("Read guide",c.guide("sample")["text"])
            self.assertRaises(c.CatalogError,c.mark,"sample","installed")
            folder=c.package_dir(e);folder.mkdir(parents=True);(folder/"sample.apk").write_bytes(b"x")
            c.mark("sample","installed");c.mark("sample","configured")
            self.assertTrue(c.progress()["sample"]["configured"])
            self.assertEqual(c.receipt_path().stat().st_mode&0o777,0o600)
            c.mark("sample","reset")
            self.assertEqual(c.progress(),{})
    def test_github_catalog_private_pin_and_denial(self):
        data=json.dumps(self.fixture()).encode()
        response=json.dumps(dict(encoding="base64",size=len(data),sha=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest(),content=base64.b64encode(data).decode()))
        with tempfile.TemporaryDirectory() as d, patch.object(c,"config_path",return_value=Path(d)/"catalog"), patch.object(c.shutil,"which",return_value="/bin/gh"):
            with patch.object(c,"run",side_effect=c.CatalogError("unavailable")):
                with self.assertRaisesRegex(c.CatalogError,"access denied"): c.import_github_catalog("owner/repo","a"*40)
            self.assertFalse(c.config_path().exists())
            with patch.object(c,"run",side_effect=["true",response]) as runner:
                self.assertEqual(c.import_github_catalog("owner/repo","a"*40),1)
                self.assertIn("?ref="+"a"*40,runner.call_args.args[0][2])
            self.assertEqual(c.config_path().read_bytes(),data)
            with self.assertRaisesRegex(c.CatalogError,"Existing catalog preserved"):c.import_github_catalog("owner/repo","a"*40)
    def test_local_setup_api_requires_exact_origin_and_token(self):
        import portal
        with tempfile.TemporaryDirectory() as d, patch.object(c,"config_path",return_value=Path(d)/"catalog"), patch.object(c,"download_root",return_value=Path(d)/"packages"), patch.object(c,"setup_status",return_value={"tools_ready":True,"github_authorized":True}):
            server=ThreadingHTTPServer(("127.0.0.1",0),portal.Handler)
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            base="http://127.0.0.1:"+str(server.server_port)
            def send(action,body,token=True):
                h={"Content-Type":"application/json","Origin":base}
                if token:h["X-Conflux-Token"]=portal.TOKEN
                with urlopen(Request(base+"/api/owner-catalog/"+action,data=json.dumps(body).encode(),headers=h),timeout=3) as r:return json.load(r)
            try:
                with self.assertRaises(HTTPError) as err:send("import",self.fixture(),False)
                self.assertEqual(err.exception.code,403)
                self.assertEqual(send("import",self.fixture())["entries"],1)
                self.assertTrue(send("list",{})["configured"])
                self.assertNotIn("repo",send("list",{})["entries"][0])
                self.assertEqual(c.config_path().stat().st_mode&0o777,0o600)
                other=self.fixture();other["entries"][0]["name"]="Changed"
                with self.assertRaises(HTTPError) as err:send("import",other)
                self.assertEqual(err.exception.code,409)
            finally:server.shutdown();server.server_close();worker.join()
if __name__=="__main__":unittest.main()
