"""Unprivileged validated public config response and fixed schema metadata."""
from configuration_schema import CONFIG_RESULTS, SCOPES, HEX, fields, validate, validate_fixed


def validate_response(scope, response):
    if (scope not in SCOPES or not isinstance(response,dict) or
        set(response)!={"result","config","version"} or response["result"] not in CONFIG_RESULTS):
        raise ValueError("Invalid configuration response")
    view=response["config"]
    if view is not None:
        if not isinstance(view,dict) or set(view)!={"scope","values","effective","source","revision","version","effective_version","history","history_count","history_page","writable","reason","fixed"} or view["scope"]!=scope:
            raise ValueError("Invalid configuration view")
        view["fixed"]=validate_fixed(scope,view["fixed"])
        view["values"]=validate(scope,view["values"])
        view["effective"]=validate(scope,view["effective"])
        if any(v is None for v in view["effective"].values()):
            raise ValueError("Missing effective value")
        for key in ("revision","version","effective_version"):
            if not isinstance(view[key],str) or not HEX.fullmatch(view[key]): raise ValueError("Invalid revision")
        if (view["source"] not in ("service.json","profile","defaults") or type(view["writable"]) is not bool
                or view["reason"] not in ("stopped","stop_required") or not isinstance(view["history"],list)
                or len(view["history"])>20 or type(view["history_count"]) is not int or not 0<=view["history_count"]<=1000
                or type(view["history_page"]) is not int or not 0<=view["history_page"]<50):
            raise ValueError("Invalid metadata")
        for item in view["history"]:
            if (not isinstance(item,dict) or set(item)!={"version","saved_at"} or
                not isinstance(item["version"],str) or not HEX.fullmatch(item["version"])
                or type(item["saved_at"]) is not int or item["saved_at"]<0):
                raise ValueError("Invalid history")
        view["fields"]=list(fields(scope))
    if response["version"] is not None: response["version"]=validate(scope,response["version"])
    if response["result"]=="success" and view is None: raise ValueError("Missing configuration")
    return response


def unavailable(result="unavailable"):
    return {"result":result,"config":None,"version":None}
