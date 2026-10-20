# -*- coding: utf-8 -*-
"""Lighthouse：导入部署公钥 → 关机 → 绑定密钥 → 开机。老板 2026-10-06 已确认可重启。"""
import base64, json, sys, time

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, r"D:/WorkBuddyProjects/clawhunt/deploy")
# 复用 tc_api 的 call()：从其源码内联（避免 import 时执行探测）
import csv
row = list(csv.reader(open(r"C:/Users/Administrator/Downloads/SecretKey.csv", encoding="utf-8-sig").read().splitlines()))[1]
SID, SKEY = row[0], row[1]

from tencentcloud.common import credential
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile

REGION = "ap-shanghai"
INS = "lhins-gc7v26lm"
PUBKEY = 'ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQCXkB1lJXbs9HaEkbAaUnZ47Uskk9gL65TS9uKGSmRtemqb2sMPrw7QFu6FJJrfJSiIPaO4X/uHGrFkvQz+nB+uaPqWhwuO72I7mztWyQQXFJhErWZukxTwrTbdUK52MYzP5N2sLwOFHL6fnhI8odY8aC80WRCSwQ8eNs0Gq+n4lxm6ekpoBPPI0JOUnhWIq8YbwTrTeQjzQUZuA1bgNFhKLA2MjtdYcS//TRerICkCpEilpUwRDte4LGS/ZL7AFGJTjg5zSmxHVLEDMNMaDVEKN5yQRdzdOupSMyn9oYAx0tG2f3NCgsppJ90bmLsWN3j5masIK7HA8x9kg0GmwjzH'

def client(mod, ver):
    cred = credential.Credential(SID, SKEY)
    hp = HttpProfile(endpoint=f"{mod}.tencentcloudapi.com", reqTimeout=25)
    cm = __import__(f"tencentcloud.{mod}.{ver}.{mod}_client", fromlist=[f"{mod.capitalize()}Client"])
    return getattr(cm, f"{mod.capitalize()}Client")(cred, REGION, ClientProfile(httpProfile=hp)), \
           __import__(f"tencentcloud.{mod}.{ver}.models", fromlist=["models"])

lh, models = client("lighthouse", "v20200324")

def act(action, **params):
    req = getattr(models, f"{action}Request")()
    for k, v in params.items():
        setattr(req, k, v)
    resp = getattr(lh, action)(req)
    return json.loads(resp.to_json_string())

def state():
    d = act("DescribeInstances", InstanceIds=[INS])
    return d["InstanceSet"][0]["InstanceState"]

# 1) 导入公钥（幂等：先查）
try:
    existing = act("DescribeKeyPairs")["KeyPairSet"]
except Exception as e:
    print("list kp err:", str(e)[:150]); existing = []
kp_name = "cph_deploy_20261006"
mine = [k for k in existing if k.get("KeyName") == kp_name]
if not mine:
    r = act("ImportKeyPair", KeyName=kp_name, PublicKey=PUBKEY)
    print("ImportKeyPair:", json.dumps(r)[:150])
else:
    print("keypair already exists:", mine[0].get("KeyId"))

# 2) 关机
st = state()
print("current state:", st)
if st == "RUNNING":
    print("stopping...")
    act("StopInstances", InstanceIds=[INS])
    while state() != "STOPPED":
        time.sleep(6)
        print("  state:", state(), flush=True)
# 3) 绑定
r = act("AssociateInstancesKeyPairs", KeyIds=[mine[0]["KeyId"]], InstanceIds=[INS]) if mine else None
print("BindKeyPair:", json.dumps(r)[:200])
# 4) 开机
act("StartInstances", InstanceIds=[INS])
print("start issued; waiting RUNNING...")
while state() != "RUNNING":
    time.sleep(6)
    print("  state:", state(), flush=True)
print("=== INSTANCE BACK UP ===")
