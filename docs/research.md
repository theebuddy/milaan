# Why Milaan exists

Checked 27 December 2026, from public pages only. "Milaan" is Hindi for matching one thing against another.

## The problem
Before paying a supplier, a company should compare the invoice with the order and with what arrived. Doing this by hand is slow, and mistakes cost real money.

| What we found | Source | How strong it is |
|---|---|---|
| 53% of accounts payable teams named invoice exceptions as their top challenge | Ardent Partners 2024, quoted by [Parseur](https://parseur.com/blog/ai-in-accounts-payable) | Survey, seen second-hand |
| Only 4% of 225 mid-size company leaders had automated payables with no manual step, and 48% saw little or no saving | 2025 survey reported by CFO.com, quoted by [Parseur](https://parseur.com/blog/ai-in-accounts-payable) | Survey, seen second-hand |
| Suppliers may add or remove a character so an old invoice number looks new | [Clear](https://www.clear.in/s/accounts-payable-duplication) | An Indian vendor's guide |
| A demo hid white, 1-point text in an invoice. The AI read it, returned the attacker's bank account and marked the invoice approved | [Stefano Demiliani, 13 November 2026](https://demiliani.com/2026/11/13/ai-and-prompt-injections-the-invoice-that-approves-itself/) | A working demonstration, not a reported theft |
| The best of eight AI models read 96.5% of clean digital invoices correctly and 92.7% of scans | Fraunhofer IAIS, [arXiv 2509.04469](https://arxiv.org/abs/2509.04469), quoted by Parseur | Benchmark, seen second-hand |

Most of these come from companies that sell such software, so they have a reason to make the problem sound big.

## What existing tools say they do
"Not shown" means the page we read did not mention it. The product may still have it.

| | Matches order and receipt | Finds duplicates | Flags changed bank details | Person approves | Hidden text in a PDF | Indian 45-day payment date |
|---|---|---|---|---|---|---|
| [Ramp](https://ramp.com/accounts-payable) | Yes | Mentioned in general terms | Yes | Yes | Not shown | Not shown |
| [Zoho Books BillPay](https://www.zoho.com/us/books/help/billpay-addon/bill-reconciliation.html) (paid add-on) | Yes | Not checked | Not checked | Not checked | Not checked | Not checked |
| [Clear](https://www.clear.in/s/2-way-3-way-matching) | Yes | Yes, using GST numbers | Not found | Not checked | Not checked | Not checked |
| **Milaan** | Yes | Yes, including altered numbers | Yes | Yes, always | Yes | Yes |

We also tried Rossum, Nanonets and Happay, but could not read their product pages. For Zoho and Clear we read search summaries of their pages, not every page.

**Borrowed:** matching the order, the receipt and the invoice, which is standard practice. The defences against hidden text follow Demiliani's article.
**Added:** pencil marks on the invoice itself, so a person sees *where* the problem is, and one place that puts Indian GST, MSME dates and AI-trick checks together.

## What we decided
1. Plain code does the checking. The same invoice always gets the same answer.
2. The AI only reads the page and suggests a next step. It has no tool to approve, pay, email or change a record.
3. The reader has no field called "approved", so a document can't answer that question about itself.
4. The AI reader is given a picture of the page. Text hidden in the file never reaches it.
5. A possible fraud always means "hold", even if the AI says otherwise.
6. The payment list takes bank details from our own records, never from the invoice.
7. The AI runs only when a person presses the button, because it costs money.

## Payment dates
Micro and small suppliers must be paid within 15 days when nothing is agreed in writing, or within the agreed time up to 45 days. A buyer who pays later can deduct the cost only in the year it pays. Tax articles say this rule moved from section 43B(h) of the 1961 Act to section 37(2)(g) of the 2025 Act with the same meaning ([TaxGuru](https://taxguru.in/income-tax/msme-45-day-payment-rule-suppliers-guide-recovering-overdue-dues.html), [Tally](https://tallysolutions.com/accounting/section-43b-h-msme-payment-rules-compliance/)). We could not open the official text, so check it before relying on it. Milaan counts from the day the email arrived; the law counts from acceptance of the goods, which can differ.

## How it compares with a real product
| Area | Milaan | A real system |
|---|---|---|
| Explaining a finding | Clear strength | Varies |
| Tricks aimed at AI | Tested on two kinds | Not shown on the pages we read |
| Reading any invoice | Weak without AI, not yet measured with it | Trained on many real invoices |
| Invoices with several pages | Reads the first page and warns | Handles them |
| Connecting to Tally, SAP or a bank | None | Essential |
| Logins and two-person approval | None | Essential |

**Verdict:** a clear demonstration of safe AI in finance, and far from something a company could switch on.

## Questions to ask someone in accounts
- When an invoice doesn't match, what do you do first?
- How do you confirm a supplier's new bank account?
- Which mismatches are usually our own records being late?
