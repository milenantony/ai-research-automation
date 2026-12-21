# ADR-004: Modular monolith

## Status

Accepted and implemented.

## Context

PaperX combines a web API, research processing, persistence, and workflow execution. Separate deployments would add operational and coordination work.

## Decision

Keep the backend in one deployable Python application with separate route, service, model, and schema modules. Run the React frontend separately in development or serve its built assets from the backend in the full application image.

## Consequences

The application can share database state and call research services directly. Long-running work still needs explicit checkpoints, coordination, and recovery. The workflow runner provides these within the backend process. Independent scaling of individual processing stages would require further deployment work.

## Review conditions

Revisit the decision when measured resource contention, workload volume, or release requirements justify independent workers or services.
