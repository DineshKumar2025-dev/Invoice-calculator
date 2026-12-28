# Questions and Assumptions

## Questions for the council

| Question | Why it matters |
|---|---|
| Which invoice formats do suppliers submit? | Determines OCR and preview requirements |
| Which currencies should be supported? | Currency validation |
| Are vendor records available? | Vendor identity verification |
| May one vendor reuse an invoice number? | Duplicate policy |
| What tax rules apply? | Financial validation |
| What happens at low OCR confidence? | Human review workflow |
| Is automatic approval allowed? | Payment safety |
| What retention and privacy rules apply? | Storage and external AI use |
| Is there a payment-system integration? | Future workflow integration |

## Assumptions

- The demonstration supports PDF, JPG, JPEG and PNG.
- INR is the default currency.
- Vendor plus normalized invoice number identifies a potential duplicate.
- The SHA-256 file hash detects exact repeated uploads.
- AI extraction is assistance only; Python performs verification.
- Missing fields, mismatches and duplicates require human review.
- Approving an invoice is blocked while verification warnings remain.
- The application does not initiate payments.
- Gemini is optional and synthetic documents should be used for demonstrations.
