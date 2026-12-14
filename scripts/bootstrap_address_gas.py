"""Create only a separate Address project using the existing authorized clasp OAuth.
Never read, change, or reuse the Scheduler project's properties or source on Google.
Do not print OAuth credentials or response bodies on errors.
"""
import json
from urllib.request import urlopen
from urllib.error import HTTPError
from deploy_gas import get_access_token, request_json
BASE = "https://script.googleapis.com/v1/projects"
RAW = "https://raw.githubusercontent.com/lab-google/Address/29bdbaaa583a777c1004745f2586d678f5e7794b/google-batch/gas/"
def main():
    sources = []
    for name, typ, path in (("Code","SERVER_JS","Code.gs"),("appsscript","JSON","appsscript.json")):
        with urlopen(RAW + path, timeout=30) as f:
            source = f.read().decode()
        sources.append({"name":name,"type":typ,"source":source})
    headers = {"Authorization": "Bearer " + get_access_token(), "Content-Type": "application/json"}
    def api(url, method="GET", obj=None):
        return request_json(url, method=method, data=json.dumps(obj).encode() if obj is not None else None, headers=headers)
    project = api(BASE, "POST", {"title":"Address Direct Query"})
    sid = project["scriptId"]
    print("ADDRESS_SCRIPT_ID="+sid, flush=True)
    url = BASE+"/"+sid
    api(url+"/content","PUT",{"files":sources})
    version = api(url+"/versions","POST",{"description":"Address direct query relay"})
    deployment = api(url+"/deployments","POST",{"versionNumber":version["versionNumber"],"manifestFileName":"appsscript","description":"Address direct query relay; inactive until owner configures properties"})
    print("ADDRESS_DEPLOYMENT_ID="+deployment["deploymentId"], flush=True)
    for entry in deployment.get("entryPoints",[]):
        if entry.get("entryPointType") == "WEB_APP":
            print("ADDRESS_GAS_URL="+entry["webApp"]["url"], flush=True)
    print("Created standalone project. Owner must authorize and configure dedicated token/CAPTCHA before enabling queries.")
if __name__ == "__main__":
    try: main()
    except Exception as e:
        print("Bootstrap incomplete:", str(e) if isinstance(e,RuntimeError) else type(e).__name__, flush=True)
        raise SystemExit(1)
