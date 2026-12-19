# Transaction Policy

## Channels supported
- **UPI:** Instant P2P and P2M; 24x7 except maintenance windows.
- **IMPS:** Instant interbank transfer up to INR 5 lakh per transaction (typical retail limit).
- **NEFT:** Batch settlement in half-hourly batches (48 a day); available 24x7, 365 days a year, including holidays (RBI, since 16 December 2019). No minimum amount; NexaBank's online limit is INR 10 lakh per day.
- **RTGS:** Real-time gross settlement, one transaction at a time; minimum INR 2 lakh, no RBI upper limit (bank limits apply); available 24x7, 365 days a year, including holidays (RBI, since 14 December 2020).

## Transaction status definitions
- **Success:** Funds debited/credited as per channel rules; reference number generated.
- **Failed:** No final debit or debit reversed; failure reason code available in app.
- **Pending:** Awaiting confirmation from NPCI, beneficiary bank, or clearing house.
- **Reversed:** Original debit credited back to sender account.

## NEFT and RTGS timelines
- NEFT: credited in the next half-hourly batch, usually within 30 minutes to 2 hours. The beneficiary bank must credit within 2 hours of the batch, or pay penal interest.
- RTGS: credited almost immediately, any time of day; the beneficiary bank must credit within 30 minutes.
- Choosing between them: NEFT for any amount, RTGS for INR 2 lakh and above when it must arrive at once. Both run 24x7; neither is limited to banking hours.
- Wrong IFSC or account number may result in rejection or credit to wrong account; recovery requires beneficiary bank coordination.

## Failed transaction analysis
- UPI failures with debit: auto-reversal within 24-48 hours per NPCI guidelines.
- NEFT/IMPS failures: no debit if marked failed; if debited and returned, 1-3 business days.
- Customers should not repeat the same payment until final status is confirmed.

## Duplicate transactions
- Duplicate debits for the same merchant and amount within a short window should be reported with both reference numbers.
- System duplicate detection flags same amount, same beneficiary, within 10 minutes for review.
- Refund of genuine duplicate is processed within 5-7 working days after verification.

## Transaction lookup
- Customers can search by internal transaction ID (TXN reference) or UTR / bank reference number.
- Mini statement shows last 10 transactions; full statement available for download (PDF) for 12 months online.

## Limits and holds
- Large transactions may trigger additional OTP or cooling period for new beneficiaries.
- Regulatory holds on suspicious transactions may delay credit until customer confirmation.

## International remittances
- Outward remittance requires purpose code, PAN, and Form A2 for amounts above thresholds.
- SWIFT transfers take 2-5 business days depending on correspondent banks.
