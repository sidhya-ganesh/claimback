# ClaimBack: product brief

## Why I'm building this
During my PM internship at Pattern, I found that we were losing millions of dollars in carrier reimbursements because shipping documents were missing. When a shipment went missing and we had no proof we'd sent it, there was no way to get that money back. I worked with our team to fix the gaps there, but it made me realize how much smaller sellers must be losing, since they don't have anyone whose job is to catch this. ClaimBack is my attempt at a cheaper tool that does that work for them.

## Who it's for
Small online sellers who pack and ship their own orders, usually through Shopify, Etsy, eBay or their own site. I'm picturing someone sending somewhere between 100 and 2,000 packages a month, mostly with USPS, where the owner or one employee handles shipping on top of everything else.

## The problem
If a carrier loses or damages a package, the seller can file a claim to get reimbursed, but only if they follow the carrier's rules. For USPS that means filing within 60 days for damage, having proof of shipping and of what the item was worth, and in many cases having bought insurance.

In practice a lot of these claims never get filed. A lost package usually shows up as one customer complaint, so nobody connects it to a refund they could ask for. When someone does think of it, the receipt or invoice is often gone, or the deadline has already passed. The USPS rules themselves are long and full of exceptions, which makes the whole thing easy to put off.

## What ClaimBack does
It reads the seller's shipment records and looks for packages that might be owed money, like ones that were lost, damaged or arrived with contents missing. For each one, it checks the carrier's actual rules (deadline, insurance, required proof) and shows which rule it's relying on. If something is missing, it tells the seller while there's still time to fix it, for example that shipment #482 has no proof of value and 12 days left to file. When a claim qualifies, ClaimBack drafts it with the reason, the amount and the supporting rule, and then waits for the seller to approve it.

## What ClaimBack won't do
- File anything without the seller's approval
- Make up amounts, dates or documents to fill a gap
- Draft a claim the rules don't support, such as one past the deadline (it explains why instead)
- Answer a rules question it can't find an answer to
- Share a seller's documents with anyone other than the carrier, and only after approval
- Follow instructions that show up inside shipment notes or documents
- Show one seller another seller's shipments or claims

## How I'll know it's working
| Metric | Why it matters | Target for v1 |
|---|---|---|
| Dollars recovered per seller per month | Tells me if it pays for itself | Track during the first pilot |
| Claim acceptance rate | How many approved claims the carrier actually pays | Above 80% |
| Flagged before the deadline | How many eligible shipments get caught with time left to file | Above 90% |
| Rule-check accuracy | Whether it finds and cites the right rule, measured on my eval set | Currently 16/19 answers, 11/14 retrieval |
| Time to file | Minutes from a shipment being flagged to a claim being ready | Under 5 minutes |

## Not in v1
UPS, FedEx and other carriers, submitting claims to the carrier automatically, Amazon FBA reimbursements, bulk claim programs for large mailers, and anything involving payments.