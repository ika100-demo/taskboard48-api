# ADR-001: Postgres task storage

**Status:** Proposed (2026-12-15)

## Context

<!-- why a decision is needed: the forces and constraints -->

## Decision

Tasks are stored in Postgres through psycopg 3 and psycopg_pool with plain SQL; the service creates its schema itself, no migration tool

## Consequences

<!-- what becomes easier or harder, what a later change must keep -->
