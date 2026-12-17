# Isolated Firewall Impact Experiment

## Topology
ica-client: 10.200.1.1/24
ica-lab: 10.200.1.2/24
Connected through a veth pair on debian-control.

## Observed results
1. HTTP was accessible before applying the candidate.
2. A valid nftables rule dropping TCP port 80 caused a curl timeout.
3. The drop counter recorded 6 packets and 360 bytes.
4. Removing the candidate table restored HTTP 200.

## Scope
This verifies behavior in an isolated lab.
It does not prove that a configuration is safe for production.

## Automated verification
| Candidate | Baseline | After change | Recovery | Exit |
|---|---|---|---|---|
| allow-http | 200 | 200 | 200 | 0 |
| block-http | 200 | Timeout | 200 | 1 |

## Unhealthy baseline safeguard

With the HTTP fixture stopped:
- The runner reported an unhealthy baseline.
- The candidate was not applied.
- The namespace ruleset remained empty.
- The wrapper returned exit code 2 and saved a report.

After restarting the HTTP fixture:
- The allow-http candidate passed.
- Cleanup and recovery checks succeeded.
- The wrapper returned exit code 0.

This prevents an existing outage from being blamed on the candidate.

## Invalid configuration test
The invalid-syntax fixture deliberately contains an unclosed table.
The baseline passed, but nftables syntax validation failed.
Application, impact testing, cleanup and recovery were not reached.
The lab ruleset remained empty.

The JSON report recorded decision "error", runner exit code 2,
and no event parsing errors.

## Reporter decision tests
The event evaluation logic is tested independently of the firewall lab.

Nine automated tests cover:
- Successful and disruptive candidates.
- Missing evidence and missing recovery.
- Failed cleanup or recovery.
- Exit codes that contradict stage results.
- Duplicate, out-of-order and malformed events.

Run from the repository root:
```bash
python3 -m unittest discover -s tests -p 'test_candidate_report.py' -v
```

These tests require no sudo or network namespaces.
All nine tests passed.

## Multiple required services

The lab runs HTTP fixtures on ports 80 and 8080.
Both must return HTTP 200 during baseline, impact and recovery.

| Candidate | Impact: 80 | Impact: 8080 | Recovery | Exit |
|---|---|---|---|---|
| allow-http | 200 | Timeout | Both 200 | 1 |
| allow-required-services | 200 | 200 | Both 200 | 0 |

The earlier port-80-only check accepted allow-http.
Requiring both connections exposed the blocked port 8080.

These are simulated service requirements, not yet an actual
application-to-API dependency.

## Per-service reports and automated tests

Candidate reports now use schema version 3.

Each service result records:
- Phase: baseline, impact or recovery.
- Destination port.
- Passed or failed status.
- HTTP response status, or null when no response was received.
- curl exit code.

The parser checks required results, duplicate entries and consistency
between service outcomes and stage outcomes.

Verified with the updated reporter:
- allow-http: port 8080 blocked; both services recovered; exit 1.
- allow-required-services: both services preserved; exit 0.
- invalid-syntax: rejected before application; exit 2.

All 17 unit tests passed locally and in GitHub Actions.

The two HTTP listeners model required connections.
An actual application-to-API dependency is not implemented yet.

## Phase 4: Configurable service requirements

Verified on December 17, 2026.

### Implementation

Service requirements are now declared in
config/requirements.json instead of being hardcoded in the runner.

The configuration defines:

- Required service names.
- Destination ports and HTTP paths.
- Expected HTTP response statuses.
- Connection and request timeouts.

The source namespace and target address remain restricted
to the isolated lab.

The Python report generator validates the configuration before
starting the privileged runner. The same configuration snapshot
is used throughout baseline, impact and recovery checks.

### Schema 4 reports

Candidate reports now include the validated requirements snapshot.

Each service result records:

- Experiment phase.
- Service name.
- Destination port.
- HTTP path.
- Expected HTTP status.
- Passed or failed status.
- Observed HTTP status.
- curl exit code.

The requirements-aware parser validates the identity, completeness
and consistency of service evidence.

### Live verification results

| Candidate | Required ports | Impact: 80 | Impact: 8080 | Decision | Exit |
|---|---|---|---|---|---|
| allow-required-services | 80, 8080 | 200 | 200 | passed | 0 |
| allow-http | 80, 8080 | 200 | Timeout | blocked | 1 |
| block-http | 80, 8080 | Timeout | 200 | blocked | 1 |
| invalid-syntax | 80, 8080 | Not run | Not run | error | 2 |
| allow-http | 80 | 200 | Not checked | passed | 0 |

All applied candidates were removed successfully.
Recovery checks passed for every declared service.

The invalid-syntax candidate was rejected before application.

All five reports contained no event or service parsing errors.

### Configurable decision-making

The same allow-http candidate was evaluated with two different
requirements configurations.

When ports 80 and 8080 were required, the candidate was blocked.

When only port 80 was required, the candidate passed.

The second experiment produced three service results rather than six.
Its report retained the single-service requirements snapshot even
after the original configuration was restored.

This demonstrates that candidate decisions depend on declared
service requirements rather than a fixed list of ports.

It does not establish that undeclared services remain accessible.

### Final lab verification

After testing:

- The original two-service configuration was restored.
- The isolated nftables ruleset was empty.
- Both HTTP listeners returned HTTP 200.
- All 43 unit tests passed locally.

### Current limitations

The HTTP listeners still simulate independent required connections.

HTTP HEAD probes verify response status, not application transactions
or response bodies.

Automatic dependency discovery, production deployment and production
rollback are outside the current implementation.
