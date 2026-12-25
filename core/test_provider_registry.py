# TIMESTAMP START 2026-12-24T16:10:28-05:00 | REVISION R000099
import tempfile,unittest
from pathlib import Path
from dataclasses import replace
from provider_registry import AdapterBinding,register,FIXTURE_REGISTRY
from broker import Broker,Refusal
from route_budget import RouteAuthorityBroker
from adapters import scope_digest,observed_receipt
from owner_intake import approval_challenge
class RegistryTests(unittest.TestCase):
 def setUp(self):
  self.c=AdapterBinding("Claude","claude-a","a"*64,"included","b"*64,("coding",))
  self.g=AdapterBinding("Grok","grok-a","c"*64,"included","d"*64,("research",))
  self.registry=register([self.c,self.g],verify_registration=lambda _:True)
  self.scope={"target":"P","template":"test","input_ids":[],"tools":[],"destinations":[],"cost_tier":"included"}
  self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"broker.sqlite"
 def tearDown(self):self.tmp.cleanup()
 def test_extensible_and_unregistered_denial(self):
  b=Broker(self.path,lambda:100,registry=self.registry)
  b.enroll("Coordinator","card","P","Claude","Grok","s",scope_digest(self.scope),"unit",verified_owner=True)
  self.assertEqual(b.task("card")["worker"],"Claude")
  with self.assertRaises(Refusal):b.enroll("Coordinator","x","Q","Unregistered","Coordinator","s",scope_digest(self.scope),"unit",verified_owner=True)
  b.db.close()
 def test_registration_verified_no_alias_or_metered(self):
  for rows in ([self.c,replace(self.g,provider="claude")],[self.c,replace(self.g,route_id="claude-a")],[replace(self.c,billing_mode="metered")],[replace(self.c,provider="Coordinator")]):
   with self.assertRaises(ValueError):register(rows,verify_registration=lambda _:True)
  with self.assertRaises(ValueError):register([self.c],verify_registration=lambda _:False)
 def test_registry_change_requires_new_generation(self):
  b=Broker(self.path,lambda:100,registry=self.registry);b.db.close()
  new=register([self.c],verify_registration=lambda _:True)
  with self.assertRaises(Refusal):Broker(self.path,lambda:100,registry=new)
  b=Broker(self.path,lambda:100,registry=self.registry);b.db.close()
 def test_receipt_and_exact_owner_challenge(self):
  a={"worker":"Claude","card":"C","dispatch":"e"*64}
  self.assertEqual(observed_receipt("Claude","J",a,"f"*64,native_verified=True,result_verified=True,registry=self.registry).provider,"Claude")
  with self.assertRaises(Refusal):observed_receipt("Claude","J",a,"f"*64,native_verified=True,result_verified=True,registry=FIXTURE_REGISTRY)
  task=[{"card":"C","revision":1,"worker":"Claude","scope":self.scope,"expires":150}]
  self.assertNotEqual(approval_challenge(task,self.registry),approval_challenge(task,register([self.c],verify_registration=lambda _:True)))
 def test_registered_native_route_bound_to_exact_config(self):
  obs={"receipt_id":"native-1","grant_id":"grant","worker":"Claude","route_id":"claude-a","pool_id":"pool","window_id":"w","window_end":180,"observed":100,"remaining_units":2,"unit":"unit","billing_mode":"included","metered_enabled":False,"config_digest":"a"*64}
  grant={"id":"grant","worker":"Claude","units":1,"expires":160,"cost_tier":"included"}
  env={"envelope_id":"E","issuer_id":"OWNER","source":"verified_owner_chat","source_receipt":"MSG","card":"C","revision":1,"scope_hash":scope_digest(self.scope),"not_before":90,"expires":150,"worker":"Claude","provider_registry_digest":self.registry.fingerprint}
  b=RouteAuthorityBroker(self.path,lambda:100,lambda:1,"boot",lambda _:True,lambda _:True,lambda:True,lambda *a:True,lambda _:True,read_route=lambda *a:obs,verify_route=lambda _:True,registry=self.registry)
  b.enroll("Coordinator","C","P","Claude","Coordinator","sender",scope_digest(self.scope),"unit",verified_owner=True)
  b.record_observation("Coordinator","grant","Claude")
  with self.assertRaises(Refusal):b.admit("Coordinator","C",1,"Claude",self.scope,dict(env,provider_registry_digest="e"*64),grant,{},seconds=30)
  with self.assertRaises(Refusal):b.admit("Coordinator","C",1,"Claude",self.scope,{k:v for k,v in env.items() if k!="provider_registry_digest"},grant,{},seconds=30)
  dispatch,epoch=b.admit("Coordinator","C",1,"Claude",self.scope,env,grant,{},seconds=30)
  b.begin_dispatch("Coordinator",dispatch,epoch,scope=self.scope,board={})
  self.assertTrue(b.dispatch_permitted("Coordinator",dispatch,epoch,scope=self.scope,board={}))
  obs["config_digest"]="f"*64
  self.assertFalse(b.dispatch_permitted("Coordinator",dispatch,epoch,scope=self.scope,board={}))
  b.db.close()
 def test_registry_row_tamper_fails(self):
  b=Broker(self.path,lambda:100,registry=self.registry)
  b.db.execute("UPDATE provider_registry_binding SET fingerprint=?",(FIXTURE_REGISTRY.fingerprint,))
  with self.assertRaises(Refusal):b.check_registry()
  with self.assertRaises(Refusal):b.enroll("Coordinator","C","P","Claude","Coordinator","sender",scope_digest(self.scope),"unit",verified_owner=True)
  b.db.close()
# TIMESTAMP END 2026-12-24T16:10:28-05:00 | REVISION R000099
