# WasteWatch report

2026-10-01 to 2026-11-29 (60 days) · AWS, Google Cloud, Microsoft, Oracle · USD

## Bottom line

- **Monthly spend:** $58,725
- **Savings found:** $8,699/month (15% of spend), range $5,251-$11,376, after removing double counting
- **Anomalies to explain:** $12,270/month at the current rate
- **Untagged spend:** $2,734/month can't be assigned to an owner

## Spend by provider

| Provider | Monthly spend |
|---|---|
| AWS | $15,491 |
| Microsoft | $15,342 |
| Google Cloud | $15,016 |
| Oracle | $12,877 |

## Top findings

| ID | Finding | Provider | Savings / month (base) | Range | Confidence | Effort |
|---|---|---|---|---|---|---|
| COM-946401 | Steady on-demand compute on Google Cloud: commit ~$197/day | Google Cloud | $1,651 | $1,100-$2,201 | medium | low |
| COM-49895b | Steady on-demand compute on Oracle: commit ~$209/day | Oracle | $1,647 | $1,098-$2,196 | medium | low |
| COM-2fa4ed | Steady on-demand compute on Microsoft: commit ~$188/day | Microsoft | $1,503 | $1,002-$2,004 | medium | low |
| EGR-9cab2e | Data transfer is 19% of AWS spend | AWS | $580 | $290-$1,016 | low | high |
| IDL-5653ab | Idle VM search-prod-01 (VM.Standard.E5.Flex 4 OCPU on-demand x4) | Oracle | $351 | $175-$351 | high | low |
| IDL-b28213 | Idle VM payments-staging-00 (c3-standard-4 on-demand x2) | Google Cloud | $304 | $152-$304 | high | low |
| IDL-53d6d6 | Idle VM payments-staging-00 (Standard_D4s_v5 on-demand x2) | Microsoft | $280 | $140-$280 | high | low |
| UCM-16dc9b | Reservation only 64% utilized | Microsoft | $262 | $0-$523 | high | medium |
| RSZ-285dba | Oversized VM platform-prod-02 (Standard_D4s_v5 on-demand x4) | Microsoft | $252 | $168-$280 | medium | medium |
| RSZ-442bee | Oversized VM data-staging-03 (m7i.xlarge on-demand x3) | AWS | $199 | $133-$221 | medium | medium |
| IDL-c267c4 | Idle VM payments-staging-00 (VM.Standard.E5.Flex 4 OCPU on-demand x2) | Oracle | $175 | $87-$175 | high | low |
| UNA-61211e | Unattached volume search-vol-7 (pd-ssd 1000 GB) | Google Cloud | $172 | $138-$172 | high | low |
| RSZ-7480f5 | Oversized VM growth-prod-04 (VM.Standard2.4 on-demand x2) | Oracle | $167 | $111-$186 | medium | medium |
| IDL-caf63b | Idle VM search-prod-01 (Standard_D4s_v5 on-demand x1) | Microsoft | $140 | $70-$140 | high | low |
| RSZ-1cec03 | Oversized VM platform-prod-02 (m7i.xlarge on-demand x2) | AWS | $132 | $88-$147 | medium | medium |

## Anomalies to explain

Not counted as savings until someone confirms the spike is unintended.

- **ANM-100e7b** BigQuery on Google Cloud (google-data) up 4.2x since 2026-11-26: $1,640 above baseline so far, $12,270/month if it continues. Find the change behind the spike (deploys, query patterns, new jobs) and confirm it's intended.

## By category

### Idle resources (6, $1,342/month)

- **IDL-5653ab** Idle VM search-prod-01 (VM.Standard.E5.Flex 4 OCPU on-demand x4). Stop the instance, keep a snapshot for 14 days, then terminate if no one objects. *Evidence: avg_cpu: 2.9, max_cpu: 8.9, days_measured: 30, sub_account: oracle-prod, region: us-phoenix-1.*
- **IDL-b28213** Idle VM payments-staging-00 (c3-standard-4 on-demand x2). Stop the instance, keep a snapshot for 14 days, then terminate if no one objects. *Evidence: avg_cpu: 2.0, max_cpu: 5.2, days_measured: 30, sub_account: google-staging, region: europe-west1.*
- **IDL-53d6d6** Idle VM payments-staging-00 (Standard_D4s_v5 on-demand x2). Stop the instance, keep a snapshot for 14 days, then terminate if no one objects. *Evidence: avg_cpu: 2.7, max_cpu: 6.4, days_measured: 30, sub_account: microsoft-staging, region: westeurope.*
- **IDL-c267c4** Idle VM payments-staging-00 (VM.Standard.E5.Flex 4 OCPU on-demand x2). Stop the instance, keep a snapshot for 14 days, then terminate if no one objects. *Evidence: avg_cpu: 2.4, max_cpu: 6.7, days_measured: 30, sub_account: oracle-staging, region: us-ashburn-1.*
- **IDL-caf63b** Idle VM search-prod-01 (Standard_D4s_v5 on-demand x1). Stop the instance, keep a snapshot for 14 days, then terminate if no one objects. *Evidence: avg_cpu: 1.3, max_cpu: 7.0, days_measured: 30, sub_account: microsoft-prod, region: westeurope.*
- **IDL-07ca68** Idle VM payments-staging-00 (r6i.large on-demand x1). Stop the instance, keep a snapshot for 14 days, then terminate if no one objects. *Evidence: avg_cpu: 3.1, max_cpu: 5.8, days_measured: 30, sub_account: aws-staging, region: us-east-1.*

### Oversized resources (8, $1,067/month)

- **RSZ-285dba** Oversized VM platform-prod-02 (Standard_D4s_v5 on-demand x4). Move to the next size down in the same family; watch p95 CPU and latency for a week. *Evidence: avg_cpu: 9.8, max_cpu: 37.7, days_measured: 30, sub_account: microsoft-prod.*
- **RSZ-442bee** Oversized VM data-staging-03 (m7i.xlarge on-demand x3). Move to the next size down in the same family; watch p95 CPU and latency for a week. *Evidence: avg_cpu: 8.7, max_cpu: 28.9, days_measured: 30, sub_account: aws-staging.*
- **RSZ-7480f5** Oversized VM growth-prod-04 (VM.Standard2.4 on-demand x2). Move to the next size down in the same family; watch p95 CPU and latency for a week. *Evidence: avg_cpu: 11.5, max_cpu: 33.0, days_measured: 30, sub_account: oracle-prod.*
- **RSZ-1cec03** Oversized VM platform-prod-02 (m7i.xlarge on-demand x2). Move to the next size down in the same family; watch p95 CPU and latency for a week. *Evidence: avg_cpu: 11.9, max_cpu: 32.4, days_measured: 30, sub_account: aws-prod.*
- **RSZ-7cdfb8** Oversized VM platform-prod-02 (VM.Standard3.Flex 8 OCPU on-demand x1). Move to the next size down in the same family; watch p95 CPU and latency for a week. *Evidence: avg_cpu: 9.5, max_cpu: 27.7, days_measured: 30, sub_account: oracle-prod.*
- **RSZ-84253c** Oversized VM data-staging-03 (VM.Standard.E5.Flex 4 OCPU on-demand x2). Move to the next size down in the same family; watch p95 CPU and latency for a week. *Evidence: avg_cpu: 8.8, max_cpu: 27.4, days_measured: 30, sub_account: oracle-staging.*
- **RSZ-a03b7d** Oversized VM data-staging-03 (c3-standard-4 on-demand x1). Move to the next size down in the same family; watch p95 CPU and latency for a week. *Evidence: avg_cpu: 14.4, max_cpu: 39.7, days_measured: 30, sub_account: google-staging.*
- **RSZ-bb0152** Oversized VM platform-prod-02 (n2-standard-4 on-demand x1). Move to the next size down in the same family; watch p95 CPU and latency for a week. *Evidence: avg_cpu: 11.2, max_cpu: 38.9, days_measured: 30, sub_account: google-prod.*

### Unattached storage (6, $386/month)

- **UNA-61211e** Unattached volume search-vol-7 (pd-ssd 1000 GB). Snapshot the volume, delete it, and delete the snapshot after the retention period. *Evidence: sub_account: google-prod, region: us-central1.*
- **UNA-7db02b** Unattached volume search-vol-7 (Block Volume 2000 GB). Snapshot the volume, delete it, and delete the snapshot after the retention period. *Evidence: sub_account: oracle-prod, region: us-ashburn-1.*
- **UNA-145278** Unattached volume search-vol-7 (Premium SSD P20 500 GB). Snapshot the volume, delete it, and delete the snapshot after the retention period. *Evidence: sub_account: microsoft-prod, region: westeurope.*
- **UNA-90f93e** Unattached volume payments-vol-6 (gp3 500 GB). Snapshot the volume, delete it, and delete the snapshot after the retention period. *Evidence: sub_account: aws-prod, region: us-east-1.*
- **UNA-dedd84** Unattached volume payments-vol-6 (Premium SSD P20 200 GB). Snapshot the volume, delete it, and delete the snapshot after the retention period. *Evidence: sub_account: microsoft-prod, region: westeurope.*
- **UNA-4a7b9c** Unattached volume search-vol-7 (gp3 200 GB). Snapshot the volume, delete it, and delete the snapshot after the retention period. *Evidence: sub_account: aws-prod, region: us-east-1.*

### Previous-generation instances (5, $175/month)

- **GEN-6ecec6** Previous-generation instance growth-prod-04 (n1-standard-8 on-demand x2). Move to the current generation of the same family and size during a maintenance window. *Evidence: matched: \bn1-, sub_account: google-prod.*
- **GEN-ab2d56** Previous-generation instance growth-prod-04 (VM.Standard2.4 on-demand x2). Move to the current generation of the same family and size during a maintenance window. *Evidence: matched: VM\.Standard[12]\., sub_account: oracle-prod.*
- **GEN-cbbd43** Previous-generation instance growth-prod-04 (Standard_D4_v2 on-demand x2). Move to the current generation of the same family and size during a maintenance window. *Evidence: matched: Standard_[A-Z]+\d+s?_v[23]\b, sub_account: microsoft-prod.*
- **GEN-867d54** Previous-generation instance growth-prod-04 (m4.xlarge on-demand x2). Move to the current generation of the same family and size during a maintenance window. *Evidence: matched: \b(m3|m4|c3|c4|r3|r4|t2|i2|d2|x1)\., sub_account: aws-prod.*
- **GEN-6a7ce0** Previous-generation instance payments-staging-06 (t2.large on-demand x3). Move to the current generation of the same family and size during a maintenance window. *Evidence: matched: \b(m3|m4|c3|c4|r3|r4|t2|i2|d2|x1)\., sub_account: aws-staging.*

### Unused commitments (2, $385/month)

- **UCM-16dc9b** Reservation only 64% utilized. Move matching workloads onto it, exchange it for a better-fitting one, or reduce it at renewal. *Evidence: utilization: 0.639, unused_per_month: 523.49, commitment_type: Reservation.*
- **UCM-58d78a** Committed Use Discount only 50% utilized. Move matching workloads onto it, exchange it for a better-fitting one, or reduce it at renewal. *Evidence: utilization: 0.504, unused_per_month: 246.24, commitment_type: Committed Use Discount.*

### Commitment opportunities (3, $4,800/month)

- **COM-946401** Steady on-demand compute on Google Cloud: commit ~$197/day. Buy a flexible commitment (savings plan / CUD / reservation) covering the steady floor. *Evidence: daily_floor: 197.15, daily_average: 198.45, percentile: 0.1, days: 60, waste_removed_monthly: 491.59, unadjusted_commitment_monthly: 5993.37.*
- **COM-49895b** Steady on-demand compute on Oracle: commit ~$209/day. Buy a flexible commitment (savings plan / CUD / reservation) covering the steady floor. *Evidence: daily_floor: 209.4, daily_average: 210.86, percentile: 0.1, days: 60, waste_removed_monthly: 876.83, unadjusted_commitment_monthly: 6365.84.*
- **COM-2fa4ed** Steady on-demand compute on Microsoft: commit ~$188/day. Buy a flexible commitment (savings plan / CUD / reservation) covering the steady floor. *Evidence: daily_floor: 188.04, daily_average: 189.12, percentile: 0.1, days: 60, waste_removed_monthly: 705.9, unadjusted_commitment_monthly: 5716.48.*

### Untagged spend (3)

- **TAG-404a14** 5 resources on AWS missing required tags. Tag with owner, cost_center, environment; enforce with a tag policy so new resources can't skip it. *Evidence: share_of_total_spend: 0.0209.*
- **TAG-a64724** 3 resources on Microsoft missing required tags. Tag with owner, cost_center, environment; enforce with a tag policy so new resources can't skip it. *Evidence: share_of_total_spend: 0.0137.*
- **TAG-9eed1d** 1 resources on Oracle missing required tags. Tag with owner, cost_center, environment; enforce with a tag policy so new resources can't skip it. *Evidence: share_of_total_spend: 0.0119.*

### Cost anomalies (1)

- **ANM-100e7b** BigQuery on Google Cloud (google-data) up 4.2x since 2026-11-26. Find the change behind the spike (deploys, query patterns, new jobs) and confirm it's intended. *Evidence: first_day: 2026-11-26, baseline_daily: 127.08, z_score: 166.9, excess_so_far: 1639.51, ongoing: True, days_elevated: 4.*

### High data transfer (1, $580/month)

- **EGR-9cab2e** Data transfer is 19% of AWS spend. Break egress down by source; add a CDN or cache for public traffic and keep chatty services in one region. *Evidence: share: 0.187, threshold: 0.1.*

## How these numbers were made

Findings come from deterministic rules over FOCUS billing data (amortized EffectiveCost), not from a model. Monthly figures scale the analyzed period to 30.4 days. Savings ranges use the assumptions in the configuration; a resource flagged by several rules is counted once.

- ora-vm-0092: counted once (rightsizing over previous_generation)
- Google Cloud commitment sized after removing $492/mo of compute waste
- Microsoft commitment sized after removing $706/mo of compute waste
- Oracle commitment sized after removing $877/mo of compute waste

Optional FOCUS columns not in the input: SkuPriceDetails.

Every change needs approval: `wastewatch proposals list` on this folder.
