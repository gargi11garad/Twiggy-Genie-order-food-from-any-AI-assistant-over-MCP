# Twiggy Genie

A food ordering application with a SQLite commerce service, a remote MCP endpoint and a web chat. The supplied dataset is included under `data/twiggy_genie_v1`.

## Run locally

```sh
python -m venv .venv
# Activate the environment for your shell
pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The demo creates a profile session from the settings panel. Signup and login are also available through the HTTP API.

## API and MCP

Create a test user with

```sh
curl -X POST http://127.0.0.1:8000/api/eval/token -H "Content-Type: application/json" -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Use the returned token as `Authorization: Bearer TOKEN` at `/mcp`. Configure a Streamable HTTP MCP client with this URL and header. The server uses stateless JSON responses to POST requests. GET returns 405 because there is no standalone server event stream. For remote clients, deploy behind HTTPS and replace the local URL with the public HTTPS URL.

Tools are `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order` and `cancel_order`. Search accepts cuisine, max_price, min_rating and max_eta filters. Preview returns a confirmation_id valid for five minutes. Place requires that ID and rejects changed carts, reused IDs and IDs from other users. Orders above INR 2,000 also require confirm_high_value.

Other routes include `POST /api/signup` with email, password and profile, `POST /api/login` with email and password, `GET /api/profile`, and `POST /api/tools/{name}` with the tool arguments. Profile supports address and optional lat/lng. Without coordinates, ETA uses the city center. Travel time assumes 18 km/h and straight-line distance. Orders advance one state every 15 seconds.

## Evaluation

```sh
python -m unittest -v
python smoke.py
python evaluate.py
```

The recorded run in `eval-results.json` covers all 40 supplied intents. It achieved **35/40** under the script's checks, with **0 detected constraint violations**, **7.85 average tool calls**, **58.22 ms average latency**, and **USD 0** model cost. These are local measurements and vary by machine. The checks inspect cart eligibility, stated price caps, confirmation prompts and expected refusal or clarification behavior. They do not establish full semantic correctness or independently measure real-world allergy safety.

Failures include a requested restaurant absent from the dataset and chicken biryani requests with no matching dish in the user's city. Genie asks for an adjustment when no match exists. The local agent uses deterministic language parsing and catalogue ranking, so it has limited coverage of free-form language. No external LLM is configured. Tool traces are sent as SSE events after the agent computes its response, and text is streamed in chunks.

## Deployment

```sh
docker build -t twiggy-genie .
docker run -p 8000:8000 -v twiggy-data:/app/storage twiggy-genie
```

The database defaults to `twiggy.db` beside the application. Set `TWIGGY_DB` to a path on the mounted volume for persistence across container replacements. Use one instance with a persistent volume for this SQLite implementation. The evaluation token endpoint is intended for the assessment environment and creates accounts without credentials. Restrict it before a general public launch. The simulator does not process payments or contact real restaurants.

## Project layout

- `commerce.py` owns persistence, filtering, cart validation and order lifecycle.
- `app.py` exposes typed HTTP tools, MCP and chat endpoints.
- `agent.py` interprets requests, ranks eligible dishes and manages preview confirmation.
- `static/index.html` contains the responsive chat and cart interface.
- `evaluate.py`, `smoke.py` and `test_commerce.py` provide reproducible checks.
