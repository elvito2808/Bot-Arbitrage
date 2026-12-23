"""Public catalog validation. A web request is never an installation."""
from maintenance_schema import catalog,revision,ident,shape
from control_protocol import RESULTS
def validate(m,d):
    if not isinstance(d,dict) or d.get("result") not in RESULTS:raise ValueError()
    if d["result"]!="success":
        shape(d,"result");return d
    if m["action"]=="maintenance_get":
        shape(d,"result catalog revision")
        if revision(catalog(d["catalog"]))!=d["revision"]:raise ValueError()
    elif m["action"]=="maintenance_request":
        shape(d,"result id")
        if not ident(d["id"]):raise ValueError()
    elif m["action"]=="maintenance_cancel":shape(d,"result")
    else:raise ValueError()
    return d
