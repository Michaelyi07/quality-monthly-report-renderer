# -*- coding: utf-8 -*-
"""腾讯云 API 只读探测。凭据从 SecretKey.csv 现读现用，不打印明文。"""
import csv, json, sys

sys.stdout.reconfigure(encoding="utf-8")
row = list(csv.reader(open(r"C:/Users/Administrator/Downloads/SecretKey.csv", encoding="utf-8-sig").read().splitlines()))[1]
SID, SKEY = row[0], row[1]

from tencentcloud.common import credential
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile

def call(mod, ver, action, params, region=None):
    cred = credential.Credential(SID, SKEY)
    hp = HttpProfile(endpoint=f"{mod}.tencentcloudapi.com", reqTimeout=20)
    cp = ClientProfile(httpProfile=hp)
    try:
        modul = __import__(f"tencentcloud.{mod}.{ver}.{mod}_client", fromlist=[f"{mod.capitalize()}Client"])
        client = getattr(modul, f"{mod.capitalize()}Client")(cred, region or "ap-shanghai", cp)
        models = __import__(f"tencentcloud.{mod}.{ver}.models", fromlist=["models"])
        req = getattr(models, f"{action}Request")()
        for k, v in params.items():
            setattr(req, k, v)
        resp = getattr(client, f"{action}")(req)
        return json.loads(resp.to_json_string())
    except Exception as e:
        return {"_err": str(e)[:220]}

cvm = call("cvm", "v20170312", "DescribeInstances", {"Limit": 20})
if "_err" not in cvm:
    for ins in cvm.get("InstanceSet", []):
        print("CVM:", ins.get("InstanceId"), ins.get("InstanceName"), "state=", ins.get("InstanceState"),
              "pub=", ins.get("PublicIpAddresses"), "key=", ins.get("KeyName"), "os=", (ins.get("OsName") or "")[:30])
else:
    print("CVM err:", cvm["_err"][:150])

for region in ("ap-shanghai", "ap-guangzhou", "ap-nanjing"):
    lh = call("lighthouse", "v20200324", "DescribeInstances", {"Limit": 20}, region=region)
    if "_err" not in lh:
        for ins in lh.get("InstanceSet", []):
            print(f"LH[{region}]:", ins.get("InstanceId"), ins.get("InstanceName"),
                  "state=", ins.get("InstanceState"), "pub=", ins.get("PublicAddresses"),
                  "key=", (ins.get("KeyPair") or {}).get("KeyName"))
    else:
        print(f"LH[{region}] err:", lh["_err"][:120])

kp = call("cvm", "v20170312", "DescribeKeyPairs", {"Limit": 20})
if "_err" not in kp:
    for k in kp.get("KeyPairSet", []):
        print("CVM KeyPair:", k.get("KeyId"), k.get("KeyName"))
else:
    print("KeyPair err:", kp["_err"][:120])
