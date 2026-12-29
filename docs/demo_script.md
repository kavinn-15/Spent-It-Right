# Spend It Right — 2-Minute Demo Script

1. **[0:00–0:20] Problem & Context**
   - Open **Campaign Workspace** (`Simulated Today: 2019-08-01` banner visible).
   - Explain: Brands waste creator budgets because follower counts don't predict current views.

2. **[0:20–0:45] Natural-Language Brief to Plan (F01–F05)**
   - Click **Use Example Request**: *"I have ₹10 lakh to promote a skincare brand targeting young adults. Build a campaign using suitable creators while minimizing financial risk."*
   - Show the structured brief, assumption chips (`15% Reserve`, `30% Max/Creator`, `Prices: SIMULATED`), and generated v1 plan.

3. **[0:45–1:15] Multi-Agent Reasoning & Buckets (F06, F11, F13, F14)**
   - Switch to **Campaign Plan**: show **Spend Now / Check First / Hold Back** summing exactly to ₹10,00,000, the approximate 80% interval, and **Pilot** release rule.
   - Switch to **Agent Intelligence**: show **Trend Scout** ("historical, as of 2019-08-01"), **Influencer Intel** (LightGBM quantiles), and **Campaign Auditor** (robust z-score flags).

4. **[1:15–1:40] Interactive Revision & Override (F09, F15)**
   - In chat or **Creator Explorer**, type `"Cut to ₹6,00,000"` or `"Why not C0042?"` — show v2 created without rewriting v1.

5. **[1:40–2:00] Approval & Honest Evaluation (F10, F12)**
   - Click **Approve Plan** (locks version in PostgreSQL).
   - Open **Evaluation Dashboard**: show real test MAE, 80% conformal coverage, baseline comparison, and honest limitations.
