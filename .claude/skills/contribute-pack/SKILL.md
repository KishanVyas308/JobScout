---
name: contribute-pack
description: Prepare a verified company or city contribution for the community packs.
---
# Contribute a pack
1. A company row needs: public proof it exists and hires in the city; a working board or careers URL (`jobscout scan --company`); a note that its terms allow automated reads. Unverified rows are not accepted.
2. Run `jobscout pack check path/to/your.csv` (or `.yaml`); fix every problem it lists. It also rejects emails, phone numbers and unsourced rent figures.
3. Never copy rows from directories with restrictive terms; remove anything private.
4. Follow `docs/contributing.md`; open a pull request only when the user says so.
