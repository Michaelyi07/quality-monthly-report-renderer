# -*- coding: utf-8 -*-
import csv, json, sys
sys.stdout.reconfigure(encoding="utf-8")
row = list(csv.reader(open(r"C:/Users/Administrator/Downloads/SecretKey.csv", encoding="utf-8-sig").read().splitlines()))[1]
SID, SKEY = row[0], row[1]
from tencentcloud.common import credential
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile
import tencentcloud.lighthouse.v20200324.lighthouse_client as lc
import tencentcloud.lighthouse.v20200324.models as md
INS = "lhins-gc7v26lm"
cred = credential.Credential(SID, SKEY)
lh = lc.LighthouseClient(cred, "ap-shanghai", ClientProfile(httpProfile=HttpProfile(endpoint="lighthouse.tencentcloudapi.com", reqTimeout=25)))

req0 = md.DescribeFirewallRulesRequest()
req0.InstanceId = INS
fw = json.loads(lh.DescribeFirewallRules(req0).to_json_string())
rules = fw.get("FirewallRuleSet", [])
print("现有规则数:", len(rules), "|", [(r.get("Port"), r.get("Protocol")) for r in rules])

if not any(r.get("Port") == "8787" for r in rules):
    keep = ("Protocol", "Port", "CidrBlock", "Action", "FirewallRuleDescription")
    new_rules = [{k: r.get(k, "") for k in keep} for r in rules]
    new_rules.append({"Protocol": "TCP", "Port": "8787", "CidrBlock": "0.0.0.0/0",
                      "Action": "ACCEPT", "FirewallRuleDescription": "cph-agent webhook"})
    req1 = md.CreateFirewallRulesRequest()
    req1.InstanceId = INS
    req1.FirewallRules = new_rules
    print("CreateFirewallRules:", lh.CreateFirewallRules(req1).to_json_string()[:150])
else:
    print("8787 已放行")
