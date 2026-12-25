# TIMESTAMP START 2026-12-24T16:44:28-05:00 | REVISION R000105
"""Anchored owner preference records, not a remote provider executor.

The host provides verified current independent anchor readback and exact owner
receipt verification. All changes require fresh authorization; no live board
text, no implicit clear, no permission or spend authority from preferences.
"""
from dataclasses import dataclass,asdict,replace
import json
from anchor import Anchor,PREFERENCE_TABLES,PREFERENCE_FULL_TABLES,ROUTE_TABLES
from broker import require,Refusal,serial,digest
from capability_evidence import (OwnerPreference,PreferenceState,policy_digest,
    preference_digest,validate_preference,sha,uint,time_ok)
from quota_pacing import Job

@dataclass(frozen=True)
class PreferenceUpdate:
    card:str
    revision:int
    scope_hash:str
    policy_digest:str
    registry_digest:str
    expected_generation:int
    prior_digest:str|None
    next_digest:str|None
    issued:int
    expires:int
    receipt_digest:str

class PreferenceLedger:
    def __init__(self,broker,generation,*,read_external,verify_external,verify_update,verify_policy):
        require(getattr(broker,"_registry_route_gate",False) is True and not broker.registry.fixture_only,"verified registered route broker required")
        require(all(callable(x) for x in (read_external,verify_external,verify_update,verify_policy)),"trusted preference adapters required")
        self.b=broker;self.read_external=read_external;self.verify_external=verify_external
        self.verify_update=verify_update;self.verify_policy=verify_policy
        names={r[0] for r in broker.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        present=set(PREFERENCE_TABLES)&names
        require(not present or present==set(PREFERENCE_TABLES),"partial preference schema; recover before use")
        require(set(ROUTE_TABLES)<=names,"route schema required")
        if not present:
            # New source candidate must bootstrap this schema before enrolling
            # actual tasks; do not change the scope of a prior live anchor.
            require("anchor_state" not in names and not broker._row("SELECT 1 FROM tasks LIMIT 1",()),"preference schema requires new verified generation")
            with broker.tx():
                broker.db.execute("""CREATE TABLE owner_preference_state(
                    card TEXT NOT NULL REFERENCES tasks(card), revision INTEGER NOT NULL,
                    scope_hash TEXT NOT NULL, policy_digest TEXT NOT NULL,
                    registry_digest TEXT NOT NULL, generation INTEGER NOT NULL,
                    preference_digest TEXT, body TEXT, receipt_digest TEXT NOT NULL,
                    PRIMARY KEY(card,revision))""")
                broker.db.execute("""CREATE TABLE owner_preference_history(
                    receipt_digest TEXT PRIMARY KEY, card TEXT NOT NULL, revision INTEGER NOT NULL,
                    generation INTEGER NOT NULL, update_digest TEXT NOT NULL,
                    UNIQUE(card,revision,generation))""")
                # TIMESTAMP START 2026-12-24T16:48:38-05:00 | REVISION R000106
                broker.db.execute("""CREATE TABLE owner_preference_dispatch(
                    dispatch TEXT PRIMARY KEY REFERENCES claims(dispatch) DEFERRABLE INITIALLY DEFERRED,
                    selection_digest TEXT NOT NULL, body TEXT NOT NULL,
                    generation INTEGER NOT NULL, preference_digest TEXT)""")
                # TIMESTAMP END 2026-12-24T16:48:38-05:00 | REVISION R000106
        self.anchor=Anchor(broker,generation)
        require(self.anchor.tables==PREFERENCE_FULL_TABLES,"preference anchor scope mismatch")
    def _external(self):
        ext=self.read_external()
        require(self.verify_external(ext) is True,"independent latest checkpoint receipt unavailable")
        return ext
    def _locked(self,external,now):
        require(self.b.db.in_transaction,"preference snapshot requires transaction")
        self.b.check_registry();require(self.anchor.verify(external),"preference anchor missing or changed")
        high=self.b._row("SELECT high FROM clock_guard WHERE singleton=1",())
        require(time_ok(now) and (high is None or now>=high[0]),"preference clock rollback")
    def _task(self,card,revision,scope,policy):
        task=self.b.task(card)
        require(type(revision) is int and task["revision"]==revision and task["scope"]==scope and not task["tracking"],"preference task changed")
        require(self.verify_policy(policy,task) is True,"capability policy not authenticated for task")
        return task
    def _row(self,card,revision):
        return self.b._row("SELECT * FROM owner_preference_state WHERE card=? AND revision=?",(card,revision))
    def _active(self,task):
        return self.b._row("SELECT 1 FROM claims WHERE target=? AND active=1",(task["target"],)) is not None
    def _pending(self,task):
        return self.b._row("SELECT 1 FROM outbox WHERE card=? AND status NOT IN ('acked','superseded')",(task["card"],)) is not None
    def record(self,update,policy,pref=None):
        """Set or explicitly clear the exact current revision. No auto-retry.
        Once committed the independent anchor must be advanced/read back before
        resolve/another change. Refuse changes while a target claim is active.
        """
        require(type(update) is PreferenceUpdate and sha(update.receipt_digest),"owner preference update receipt required")
        require(update.policy_digest==policy_digest(policy) and update.registry_digest==self.b.registry.fingerprint,"preference update configuration mismatch")
        require(uint(update.expected_generation) and uint(update.issued) and uint(update.expires) and update.expires<=update.issued+604800,"invalid owner preference window")
        require(update.prior_digest is None or sha(update.prior_digest),"invalid prior preference digest")
        require((pref is None and update.next_digest is None) or (type(pref) is OwnerPreference and update.next_digest==preference_digest(pref)),"exact owner preference body required")
        ext=self._external();now=self.b.clock()
        require(time_ok(now) and update.issued<=now<update.expires,"owner preference update expired or future-dated")
        require(self.verify_update(update,pref) is True,"owner preference update not authenticated")
        with self.b.tx():
            self._locked(ext,now)
            task=self._task(update.card,update.revision,update.scope_hash,policy)
            require(task["state"]=="Waiting" and task["attempt"]==0 and task["current_dispatch"] is None and not self._active(task) and not self._pending(task),"preference cannot preempt active or unreconciled work")
            job=Job(task["card"],task["revision"],task["scope"],"MEDIUM")
            if pref is not None:validate_preference(pref,job,policy,self.b.registry,now,lambda p:self.verify_update(update,p))
            current=self._row(update.card,update.revision);old_gen=current["generation"] if current else 0;old=current["preference_digest"] if current else None
            history=self.b._row("SELECT update_digest,generation,card,revision FROM owner_preference_history WHERE receipt_digest=?",(update.receipt_digest,))
            fingerprint=digest(asdict(update))
            if history is not None:
                require(tuple(history)==(fingerprint,old_gen,update.card,update.revision) and current is not None and current["receipt_digest"]==update.receipt_digest,"preference receipt replay or conflict")
                return old_gen
            require(update.expected_generation==old_gen and update.prior_digest==old,"preference update stale; reconcile")
            generation=old_gen+1;body=serial(asdict(pref)) if pref else None
            self.b.db.execute("INSERT INTO owner_preference_history VALUES(?,?,?,?,?)",(update.receipt_digest,update.card,update.revision,generation,fingerprint))
            self.b.db.execute("""INSERT INTO owner_preference_state VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(card,revision) DO UPDATE SET scope_hash=excluded.scope_hash,
                policy_digest=excluded.policy_digest,registry_digest=excluded.registry_digest,
                generation=excluded.generation,preference_digest=excluded.preference_digest,
                body=excluded.body,receipt_digest=excluded.receipt_digest""",
                (update.card,update.revision,update.scope_hash,update.policy_digest,update.registry_digest,generation,update.next_digest,body,update.receipt_digest))
            self.b.db.execute("INSERT INTO clock_guard VALUES(1,?) ON CONFLICT(singleton) DO UPDATE SET high=excluded.high",(now,))
            return generation
    def resolve(self,card,revision,scope,policy):
        """Read exact preference and a fresh independently anchored state.
        A missing row is held; explicit verified clear is required for absence.
        """
        ext=self._external();now=self.b.clock()
        with self.b.tx():
            self._locked(ext,now);task=self._task(card,revision,scope,policy)
            row=self._row(card,revision)
            require(row is not None and (row["scope_hash"],row["policy_digest"],row["registry_digest"])==(scope,policy_digest(policy),self.b.registry.fingerprint),"explicit owner preference state absent or changed")
            history=self.b._row("SELECT card,revision,generation FROM owner_preference_history WHERE receipt_digest=?",(row["receipt_digest"],))
            require(history is not None and tuple(history)==(card,revision,row["generation"]),"preference history mismatch")
            pref=None
            if row["preference_digest"] is not None:
                require(isinstance(row["body"],str),"active preference body absent")
                body=json.loads(row["body"]);body["routes"]=tuple(body["routes"]);pref=OwnerPreference(**body)
                require(preference_digest(pref)==row["preference_digest"],"preference body digest changed")
            else:require(row["body"] is None,"clear preference contains data")
            active=self._active(task)
            effect="running" if active else "completed" if task["state"]=="Done" else "none" if task["state"]=="Waiting" and task["attempt"]==0 and task["current_dispatch"] is None and not self._pending(task) else "uncertain"
            state=PreferenceState(card,revision,scope,row["policy_digest"],row["registry_digest"],row["preference_digest"],active,effect,row["generation"],ext["digest"],now,row["receipt_digest"])
            return pref,state
    def verify_current(self,state,policy):
        try:
            pref,found=self.resolve(state.card,state.revision,state.scope_hash,policy)
            return time_ok(state.observed) and 0<=found.observed-state.observed<=30 and replace(found,observed=state.observed)==state
        except (ValueError,Refusal,TypeError,KeyError,AttributeError):return False
    def verify_preference(self,pref,policy):
        try:
            found,_=self.resolve(pref.card,pref.revision,pref.scope_hash,policy)
            return found==pref
        except (ValueError,Refusal,TypeError,KeyError,AttributeError):return False
# TIMESTAMP END 2026-12-24T16:44:28-05:00 | REVISION R000105
