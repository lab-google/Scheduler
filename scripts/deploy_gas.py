"""Deploy only the existing scheduler source; preserve all other GAS files."""
import argparse
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "gas" / "Code.gs"
HANDLERS = ("function runMorningSchedule(", "function runEveningSchedule(", "function setupScheduler(")

def request_json(url, *, method="GET", data=None, headers=None):
    try:
        with urlopen(Request(url, data=data, headers=headers or {}, method=method), timeout=60) as response:
            return json.load(response)
    except HTTPError as error:
        # Do not output request headers, credentials, or response bodies.
        raise RuntimeError(f"Google API HTTP {error.code} ({method})") from None
    except (URLError, TimeoutError) as error:
        raise RuntimeError(f"Google API connection error ({method}): {type(error).__name__}") from None

def get_access_token():
    raw = os.environ.get("GAS_CLASPRC_JSON", "").strip()
    if raw:
        try:
            config = json.loads(raw)
            info = config.get("tokens", {}).get("default") or {}
            if not info and isinstance(config.get("token"), dict):
                settings = config.get("oauth2ClientSettings") or {}
                info = dict(config["token"], client_id=settings.get("clientId"),
                            client_secret=settings.get("clientSecret"))
            credentials = {name: info.get(name) for name in
                           ("client_id", "client_secret", "refresh_token")}
        except (ValueError, TypeError, AttributeError):
            raise RuntimeError("GAS_CLASPRC_JSON 格式無效") from None
    else:
        credentials = {name: os.environ.get("GAS_" + name.upper(), "").strip()
                       for name in ("client_id", "client_secret", "refresh_token")}
    if not all(isinstance(value, str) and value.strip() for value in credentials.values()):
        raise RuntimeError("缺少有效的 clasp 授權資料；請設定 GAS_CLASPRC_JSON")
    data = urlencode(dict(credentials, grant_type="refresh_token")).encode()
    token = request_json("https://oauth2.googleapis.com/token", method="POST",
                         data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
    if not token.get("access_token"):
        raise RuntimeError("Google OAuth 未回傳 access token")
    return token["access_token"]

def normalize(text):
    return text.replace("\r\n", "\n").rstrip("\n") + "\n"

def project_files(response):
    files = response.get("files")
    if not isinstance(files, list) or not files:
        raise RuntimeError("GAS 未回傳有效檔案清單")
    clean = [{k: f[k] for k in ("name", "type", "source")} for f in files]
    if len({f["name"] for f in clean}) != len(clean):
        raise RuntimeError("GAS 檔名重複，停止部署")
    if not any(f["name"] == "appsscript" and f["type"] == "JSON" for f in clean):
        raise RuntimeError("找不到現行 appsscript.json，停止部署以免破壞設定")
    return clean

def replace_scheduler(files, source):
    if not all(h in source for h in HANDLERS):
        raise RuntimeError("本地程式缺少既有觸發器入口")
    matches = [f for f in files if f["type"] == "SERVER_JS" and all(h in f["source"] for h in HANDLERS)]
    if len(matches) != 1:
        raise RuntimeError("無法唯一辨識線上排程器檔案；不會修改任何檔案")
    target = matches[0]["name"]
    updated = [dict(f, source=source) if f["name"] == target else dict(f) for f in files]
    changed = normalize(matches[0]["source"]) != normalize(source)
    return target, updated, changed

def equivalent(a, b):
    return {(f["name"], f["type"]): normalize(f["source"]) for f in a} == {
        (f["name"], f["type"]): normalize(f["source"]) for f in b}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Apply changes; default only compares.")
    parser.add_argument("--repair-noon", action="store_true", help="Update the noon trigger when an API executable is available.")
    args = parser.parse_args()
    script_id = os.environ.get("GAS_SCRIPT_ID", "").strip()
    if not script_id:
        raise RuntimeError("缺少 GAS_SCRIPT_ID")
    source = SOURCE.read_text(encoding="utf-8")
    url = "https://script.googleapis.com/v1/projects/" + quote(script_id, safe="") + "/content"
    headers = {"Authorization": "Bearer " + get_access_token(), "Content-Type": "application/json"}
    original = project_files(request_json(url, headers=headers))
    target, updated, changed = replace_scheduler(original, source)
    print(f"找到現行排程器檔案：{target}；保留其他 {len(original)-1} 個檔案（含 manifest）")
    if not changed:
        print("GAS 與 GitHub 排程器原始碼一致，無須更新")
        if args.repair_noon and args.apply:
            repair_noon(script_id, headers)
        return
    if not args.apply:
        print("發現程式碼差異；本次唯讀檢查，不寫入 GAS")
        return
    # Recheck immediately before replacing full content to reduce accidental overwrite.
    if not equivalent(original, project_files(request_json(url, headers=headers))):
        raise RuntimeError("線上程式碼在部署期間已變更，停止部署")
    request_json(url, method="PUT", data=json.dumps({"files": updated}, ensure_ascii=False).encode("utf-8"), headers=headers)
    actual = project_files(request_json(url, headers=headers))
    if not equivalent(updated, actual):
        raise RuntimeError("部署後回讀不一致；請確認 GAS 狀態，不會自動覆寫第二次")
    print("GAS 更新成功，已回讀確認所有檔案一致")
    if args.repair_noon:
        repair_noon(script_id, headers)


def repair_noon(script_id, headers):
    # Check only this project's scheduler activity. Never log user data or API bodies.
    query = urlencode({"scriptId": script_id, "pageSize": 50})
    try:
        rows = request_json("https://script.googleapis.com/v1/processes:listScriptProcesses?" + query,
                            headers=headers).get("processes", [])
        for handler in ("runMorningSchedule", "runNoonSchedule", "runEveningSchedule"):
            times = [r.get("startTime", "") for r in rows if r.get("functionName") == handler
                     and r.get("processType") == "TIME_DRIVEN"]
            print(handler, "latest clock execution (UTC):", max(times, default="none in last 50"))
    except RuntimeError as exc:
        print("無法讀取此專案的觸發歷史", exc)
    # Execution API requires an existing API executable deployment and OAuth
    # grants. Do not create public deployments or alter authorization scopes.
    endpoint = "https://script.googleapis.com/v1/projects/" + quote(script_id, safe="") + "/deployments"
    deployments = request_json(endpoint, headers=headers).get("deployments", [])
    executables = [d for d in deployments if any(
        e.get("entryPointType") == "EXECUTION_API" for e in d.get("entryPoints", []))]
    print("API executable count:", len(executables), "deployments:", len(deployments))
    if not executables:
        raise RuntimeError("此專案沒有 API executable，請由原觸發器帳號在 GAS 執行 repairNoonTrigger")
    if len(executables) != 1:
        raise RuntimeError("無法唯一確認 API executable")
    deployment_id = executables[0]["deploymentId"]
    url = "https://script.googleapis.com/v1/scripts/" + quote(deployment_id, safe="") + ":run"
    body = json.dumps({"function": "repairNoonTrigger", "devMode": True}).encode()
    try:
        result = request_json(url, method="POST", data=body, headers=headers)
    except RuntimeError as error:
        raise RuntimeError("無法安裝中午觸發器：" + str(error)) from None
    if result.get("error"):
        error = result["error"]
        code = error.get("code")
        # Classify known errors without logging Google response text or stack contents.
        details = [error.get("message", "")] + [detail.get("errorMessage", "") for detail in error.get("details", [])]
        message = " ".join(details).lower()
        if "invalid argument" in message or "invalid_argument" in message:
            reason = "Google 拒絕執行參數"
        elif "executable" in message or "api executable" in message:
            reason = "API executable 部署無法使用"
        elif any(term in message for term in ("permission", "authoriz", "scope", "access denied", "授權", "權限")):
            reason = "執行帳號或 OAuth 授權不足"
        elif any(term in message for term in ("not found", "not deployed", "deployment", "找不到")):
            reason = "找不到可執行的部署或函式"
        else:
            reason = "執行函式失敗"
        raise RuntimeError(f"GAS 執行 API 代碼 {code if isinstance(code, int) else '未知'}：{reason}，未確認中午觸發器")
    value = result.get("response", {}).get("result", {})
    if (result.get("done") is not True or not isinstance(value, dict)
            or value.get("installed") is not True or value.get("handler") != "runNoonSchedule"
            or value.get("time") != "11:30" or value.get("timezone") != "Asia/Taipei"):
        raise RuntimeError("未確認 runNoonSchedule 11:30 Asia/Taipei")
    print("GAS 中午觸發器已確認：11:30 Asia/Taipei")

if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, KeyError, ValueError, OSError) as error:
        # Exception strings above contain no credentials or remote source.
        print(f"部署未完成：{error}", file=sys.stderr)
        sys.exit(1)
