"""Queue the next ready collection when an online node can run it."""
import argparse
import json
import time
import urllib.error
import urllib.request


def request(center, path, method="GET", body=None):
    headers={"content-type":"application/json"}
    payload=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(center + path, data=payload, headers=headers, method=method)
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as response:
        return json.load(response)


def start_one(center):
    state=request(center, "/api/state")
    jobs=request(center, "/api/jobs?page=1&pageSize=100").get("jobs", [])
    if any(job.get("status") in {"queued", "running", "stopping"} for job in jobs):
        return False
    nodes=[node for node in state.get("nodes", []) if node.get("seen", 0)]
    for job in jobs:
        if job.get("status") != "ready":
            continue
        platform=job.get("platform")
        node=next((one for one in nodes if platform in one.get("platforms", [])), None)
        if not node:
            continue
        try:
            request(center, "/api/jobs/" + job["id"] + "/start", "POST", {"node_id": node["id"]})
            print("自动开始任务", job["id"], flush=True)
            return True
        except urllib.error.HTTPError as error:
            if error.code not in (409, 404):
                raise
    return False


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--center", required=True)
    parser.add_argument("--interval", type=float, default=5)
    args=parser.parse_args()
    while True:
        try:
            start_one(args.center)
        except Exception as error:
            print("自动开始等待工作台或手机：" + type(error).__name__, flush=True)
        time.sleep(max(1, args.interval))


if __name__ == "__main__":
    main()
