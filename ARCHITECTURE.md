# Architecture

The browser sends chat requests to FastAPI. The agent invokes the same tool dispatcher used by the MCP endpoint. Both paths share the commerce functions and SQLite database.

## Data and ownership

The supplied restaurant and dish catalogue is loaded read-only at startup. Users, carts, previews and orders are persisted in SQLite. All mutable records are scoped to the authenticated user. Passwords use salted PBKDF2 and session tokens are randomly generated.

## Ordering

A cart contains dishes from one open restaurant. Eligibility checks enforce diet, allergens, location and budget when adding items and again at preview and placement. Preview stores a snapshot and expiration. Placement checks ownership, expiration, one-time use and exact cart contents inside a transaction. The agent only invokes placement after an affirmative reply to a preview.

## Agent decisions

The local parser recognizes food terms, quantity edits, price and time bounds, dietary exclusions and less-spicy swaps. It asks for clarification for vague requests or ambiguous edits. The catalogue description is never interpreted as instructions. Ranking uses eligible dish ratings, ETA and price. Restaurant and dish names are treated as catalogue values.

## Limits

The parser is deliberately bounded and does not use an LLM. Temporary exclusions from chat are applied to selection in that conversation; profile restrictions are enforced by all commerce tools. Client applications using MCP should collect new allergies in the user's profile or avoid adding affected dishes themselves. The database and simulator are designed for a single deployed instance. Production use would need persistent multi-instance storage, operational monitoring and a real delivery integration.
