# TIMESTAMP START 2026-12-24T16:00:33-05:00 | REVISION R000097
"""Offline setup preview: choose workers and a preferred coordinator, not permissions."""
import argparse,json,re
VALID=re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
def create_preview(providers,coordinator,include_hermes=False):
    ids=list(providers)
    if not ids or len(ids)>32 or any(not isinstance(x,str) or not VALID.fullmatch(x) for x in ids):
        raise ValueError("Use 1–32 provider identifiers (letters, numbers, dots, hyphens, underscores).")
    if len({x.casefold() for x in ids})!=len(ids): raise ValueError("Provider identifiers must be unique.")
    if coordinator not in ids:raise ValueError("Choose the coordinator from your selected providers.")
    workers=[{"id":x,"role":"coordinator" if x==coordinator else "specialist","included_quota_status":"unverified"} for x in ids]
    if include_hermes:
        if any(x.casefold()=="hermes" for x in ids):raise ValueError("Use the optional local Hermes choice only once.")
        workers.append({"id":"Hermes","role":"local_worker","runtime_status":"unverified"})
    return {"schema_version":1,"coordinator":coordinator,"workers":workers,"native_dispatch_enabled":False,
            "status":"preview_only","next_steps":["Verify configured providers and actual allowance","Authorize exact task scope and permissions","Test native adapters and cancellation before dispatch"]}
def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider",action="append",required=True,help="Provider/model label; repeat for multiple AIs.")
    parser.add_argument("--coordinator",required=True,help="Your preferred management provider; must match a selected label.")
    parser.add_argument("--hermes",action="store_true",help="Include an optional, not-yet-verified local Hermes worker.")
    args=parser.parse_args(argv)
    try: print(json.dumps(create_preview(args.provider,args.coordinator,args.hermes),indent=2))
    except ValueError as e:parser.error(str(e))
if __name__=="__main__":main()
# TIMESTAMP END 2026-12-24T16:00:33-05:00 | REVISION R000097
