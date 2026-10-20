# -*- coding: utf-8 -*-
import csv, json, time, sys
sys.stdout.reconfigure(encoding="utf-8")
row = list(csv.reader(open(r"C:/Users/Administrator/Downloads/SecretKey.csv", encoding="utf-8-sig").read().splitlines()))[1]
SID, SKEY = row[0], row[1]
from tencentcloud.common import credential
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile
cred = credential.Credential(SID, SKEY)
hp = HttpProfile(endpoint="lighthouse.tencentcloudapi.com", reqTimeout=25)
import tencentcloud.lighthouse.v20200324.lighthouse_client as lc, tencentcloud.lighthouse.v20200324.models as md
lh = lc.LighthouseClient(cred, "ap-shanghai", ClientProfile(httpProfile=hp))
def act(action, **p):
    req = getattr(md, f"{action}Request")()
    for k, v in p.items(): setattr(req, k, v)
    return json.loads(getattr(lh, action)(req).to_json_string())
def state():
    return act("DescribeInstances", InstanceIds=["lhins-gc7v26lm"])["InstanceSet"][0]["InstanceState"]
print("state:", state())
if state() == "STOPPED":
    act("StartInstances", InstanceIds=["lhins-gc7v26lm"])
    print("start issued")
while state() != "RUNNING":
    time.sleep(8); print("  ", state(), flush=True)
print("=== RUNNING ===")
