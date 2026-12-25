# TIMESTAMP START 2026-12-24T16:10:28-05:00 | REVISION R000099
"""Trusted host registration contract; no model adapter is auto-installed."""
from dataclasses import dataclass,asdict
import hashlib,json,re
ID=re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
HEX=re.compile(r"[a-f0-9]{64}\Z")
LEGACY=("Antigravity","Codex","Coordinator","Gemini","Hermes")
def check(x,msg):
    if not x:raise ValueError(msg)
@dataclass(frozen=True)
class AdapterBinding:
    provider:str
    route_id:str
    config_digest:str
    billing_mode:str
    receipt_digest:str
    capabilities:tuple[str,...]
@dataclass(frozen=True)
class ProviderRegistry:
    bindings:tuple[AdapterBinding,...]
    fixture_only:bool=False
    @property
    def fingerprint(self):
        data={"fixture_only":self.fixture_only,"bindings":[asdict(x) for x in self.bindings]}
        return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    def worker_allowed(self,provider):
        return isinstance(provider,str) and (provider in LEGACY if self.fixture_only else any(x.provider==provider for x in self.bindings))
    def commander_allowed(self,provider):
        return provider=="Coordinator" or self.worker_allowed(provider)
    def route_allowed(self,provider,route,config,billing):
        if self.fixture_only:return self.worker_allowed(provider)
        return any((x.provider,x.route_id,x.config_digest,x.billing_mode)==(provider,route,config,billing) for x in self.bindings)
    def binding(self,provider,route,config):
        return next((x for x in self.bindings if (x.provider,x.route_id,x.config_digest)==(provider,route,config)),None)
# Existing exact offline fixtures remain reproducible. This does not prove a live adapter.
FIXTURE_REGISTRY=ProviderRegistry((),True)
def register(bindings,*,verify_registration):
    """Called only by the trusted owner/adapter setup, never on model or card text."""
    check(callable(verify_registration),"independent registration verifier required")
    check(isinstance(bindings,(list,tuple)) and 1<=len(bindings)<=128,"bounded registry required")
    ids={};routes=set()
    for x in bindings:
        check(type(x) is AdapterBinding,"invalid binding")
        check(isinstance(x.provider,str) and ID.fullmatch(x.provider) and x.provider.casefold()!="coordinator","invalid or reserved provider")
        check(isinstance(x.route_id,str) and ID.fullmatch(x.route_id) and x.route_id not in routes,"duplicate or invalid route")
        check(isinstance(x.config_digest,str) and HEX.fullmatch(x.config_digest) and isinstance(x.receipt_digest,str) and HEX.fullmatch(x.receipt_digest),"configuration and independent receipt digests required")
        check(x.billing_mode in ("local","free","included"),"metered route forbidden")
        check(type(x.capabilities) is tuple and 1<=len(x.capabilities)<=64 and all(isinstance(c,str) and ID.fullmatch(c) for c in x.capabilities) and len(set(x.capabilities))==len(x.capabilities),"invalid capabilities")
        check(ids.get(x.provider.casefold(),x.provider)==x.provider,"case-conflicting provider identity")
        check(verify_registration(x) is True,"registration not authenticated")
        ids[x.provider.casefold()]=x.provider;routes.add(x.route_id)
    return ProviderRegistry(tuple(sorted(bindings,key=lambda x:(x.provider,x.route_id))))
# TIMESTAMP END 2026-12-24T16:10:28-05:00 | REVISION R000099
