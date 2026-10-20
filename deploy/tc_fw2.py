# -*- coding: utf-8 -*-
"""用 ModifyFirewallRules 替换规则集（含 8787）"""
import csv
import json
import sys

sys.stdout.reconfigure(encoding="utf-8")
row = list(csv.reader(open(r"C:/Users/Administrator/Downloads/SecretKey.csv", encoding="utf-8-sig").read().splitlines()))[1]
from tencentcloud.common import credential
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile
import tencentcloud.lighthouse.v20200324.lighthouse_client as lc
import tencentcloud.lighthouse.v20200324.models as md

INS = "lhins-gc7v26lm"
lh = lc.LighthouseClient(credential.Credential(row[0], row[1]), "ap-shanghai",
                         ClientProfile(httpProfile=HttpProfile(endpoint="lighthouse.tencentcloudapi.com", reqTimeout=25)))
req0 = md.DescribeFirewallRulesRequest()
req0.InstanceId = INS
rules = json.loads(lh.DescribeFirewallRules(req0).to_json_string()).get("FirewallRuleSet", [])
keep = ("Protocol", "Port", "CidrBlock", "Action", "FirewallRuleDescription")
new_rules = [{k: r.get(k, "") for k in keep} for r in rules]
if not any(r.get("Port") == "8787" for r in new_rules):
    new_rules.append({"Protocol": "TCP", "Port": "8787", "CidrBlock": "0.0.0.0/0",
                      "Action": "ACCEPT", "FirewallRuleDescription": "cph-agent webhook"})
req1 = md.ModifyFirewallRulesRequest()
req1.InstanceId = INS
req1.FirewallRules = new_rules
print("ModifyFirewallRules:", lh.ModifyFirewallRules(req1).to_json_string()[:150])
