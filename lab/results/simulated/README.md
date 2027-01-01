# Simulated results

**Not measured on our laptops.** `lab/onelaptop.sh` made all of this on 31 December 2026 in one emulated Ubuntu 24.04 VM in the cloud (Linux 6.8, Python 3.12.3). R1, the server and both clients were network namespaces. G=99 is a placeholder, not our group number.

| Files | Made by | Application code |
| --- | --- | --- |
| `1-routing.txt` to `6-link-rates.txt`, `linkrate.csv`, `captures/` | `evidence` | The final code |
| `trials/` | `trials`, then `python -m lab.report` | Same, except an earlier version of the TLS thread-safety fix |

A short practice run of all six conditions on the final code also finished with no failed messages and a verified file. Its numbers are not included.

The VM emulated its processor, so absolute times are higher than on a real laptop. The link rates describe that VM and no physical network. Run the lab to get real values.
