# Reference inventory (external, read-only)

Reference package location: `~/EthicLens-References` (outside Git, never copied into this repository).
Verified 2026-12-09 with `sha256sum -c SHA256SUMS.txt`: **25/25 OK**.

Nothing below has been imported, parsed into rules or activated. Requirement IDs, stage
allocations (S0-S3) and acceptance criteria stay in the source files and are read per
checkpoint as needed.

| Path (relative to reference root) | SHA-256 |
|---|---|
| `00_Start_Here/F1_COMPLETE_PROMPT.md` | `51ffed5546c68bdb…` |
| `00_Start_Here/F1_STATE_AND_PLAN.md` | `00f6ae675338ad81…` |
| `01_Specification/EthicLens_Client_SRS_v3.docx` | `a5880989b1cb181b…` |
| `01_Specification/EthicLens_Client_SRS_v3.pdf` | `61cd355bab75b141…` |
| `02_Requirements/EthicLens_Implementation_Allocation_v1.csv` | `050f723451fd706d…` |
| `02_Requirements/EthicLens_Master_Requirements_Baseline_SA-4b.xlsx` | `dc28f3846dfddd29…` |
| `02_Requirements/EthicLens_SA-4b_Delta.zip` | `d85c13664a61e13c…` |
| `02_Requirements/Remaining_Blockers.csv` | `13db3ac04a10898a…` |
| `02_Requirements/Source_Audit_Delta.csv` | `cdb33c4e3de17abe…` |
| `03_Official_Sources/Common_Forms/ACQUISITION_STATUS.md` | `500b8c52842aa79b…` |
| `03_Official_Sources/Common_Forms/Form_Source_Files_4C-2c-2.csv` | `50ac9bee37379c3b…` |
| `03_Official_Sources/Common_Forms/Form_Verification_Register_4C-2c-4.csv` | `c772ecc250946342…` |
| `03_Official_Sources/ICMR - 2026 - Operational guidelines for single ethics review of multicentre research in India.pdf` | `227a659cda3579e5…` |
| `03_Official_Sources/ICMR_National_Ethical_Guidelines latest.pdf` | `c83ca7330e41e9f6…` |
| `04_Academic/EthicLens_Abstract.pdf` | `2091866910db990a…` |
| `04_Academic/EthicLens_College_Synopsis.pdf` | `c03caf3f1ae5febd…` |
| `04_Academic/Journal_Papers/Domain-Adapted_Retrieval-Augmented_Generation_for_Technical_Documentation_Enhancing_Reliability_and_Faithfulness_in_Technical_QA.pdf` | `22a3a14c8694b5aa…` |
| `04_Academic/Journal_Papers/Ethical_Considerations_and_Checklist_for_Affective_Research_With_Wearables.pdf` | `c3cb2aebe805e065…` |
| `04_Academic/Journal_Papers/Evaluating_Explanations_From_AI_Algorithms_for_Clinical_Decision-Making_A_Social_Science-Based_Approach.pdf` | `789813be09940cd9…` |
| `04_Academic/Journal_Papers/NLP-Based_Automated_Compliance_Checking_of_Data_Processing_Agreements_Against_GDPR.pdf` | `c577507600a9e802…` |
| `04_Academic/Journal_Papers/Secure_Healthcare_Access_Control_System_SHACS_for_Anomaly_Detection_and_Enhanced_Security_in_Cloud-Based_Healthcare_Applications.pdf` | `0c578cf3b990d3ea…` |
| `04_Academic/Tenure-main project.docx` | `d3f80a020b7ad50e…` |
| `05_Prototype_Reference/ORMS final feb07.html` | `b71b23cef8799f9f…` |
| `05_Prototype_Reference/README.md` | `c2672f7f716dcbe5…` |
| `README_FIRST.md` | `06f60c2ed496603e…` |

Observed facts (F1, not an import): `02_Requirements/EthicLens_Implementation_Allocation_v1.csv`
contains 268 data rows (246 current FR + 22 provisional additions per `F1_STATE_AND_PLAN.md`).

## Known gaps (recorded, not reconstructed)

- Final **Master Implementation Plan**: not present as a separate file.
- Standalone **HEGEA specification**: not present; HEGEA is described in SRS v3.0 section 4 and the College Synopsis section 3.
- **Common Forms** original downloads: not all available (see `03_Official_Sources/Common_Forms/ACQUISITION_STATUS.md`).
- F0 raw benchmark files are present locally at `~/ethiclens-setup/benchmark.py` and `benchmark-results.json` (outside Git, not rerun in F1).
