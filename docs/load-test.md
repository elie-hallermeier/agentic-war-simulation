
## qwen3.6-35b-a3b-uncensored-hauhaucs-aggressive (2026-12-05 12:18)

Server http://localhost:1234/v1, extra_body `{"chat_template_kwargs": {"enable_thinking": false}}`

| Check | Result | Details |
|---|---|---|
| (a) JSON format | FAIL | {"attempts": 3, "seconds": 96.1, "completion_tokens": 6000, "tokens_per_second": 62.4, "error": "reply: Invalid JSON: EOF while parsing a value at line 1 column 0"} |
| (b) 3 parallel calls | FAIL | {"seconds": 148.8, "aggregate_tokens_per_second": 83.9} |
| (c) prompt cache reuse | pass | {"first_round_seconds": [17.8, 17.8, 17.9, 17.6], "second_round_seconds": [1.4, 1.5, 1.4, 1.4], "ratio": 0.08} |
| (d) ~60k-token context | FAIL | {"error": "Error code: 400"} |
| (e) thinking off | FAIL | {"completion_tokens": 300, "answer": "A ceasefire is a temporary suspension of fighting between opposing forces during a conflict, usually agreed upon to allow for"} |

## qwen3.6-35b-a3b-uncensored-hauhaucs-aggressive (2026-12-05 12:42)

Server http://localhost:1234/v1, extra_body `{"reasoning_effort": "none"}`

| Check | Result | Details |
|---|---|---|
| (a) JSON format | pass | {"attempts": 1, "seconds": 8.1, "completion_tokens": 434, "tokens_per_second": 53.6, "error": null} |
| (b) 3 parallel calls | pass | {"seconds": 14.2, "aggregate_tokens_per_second": 78.9} |
| (c) prompt cache reuse | pass | {"first_round_seconds": [17.3, 17.3, 17.6, 17.8], "second_round_seconds": [1.5, 1.4, 1.5, 1.4], "ratio": 0.08} |
| (d) ~60k-token context | pass | {"prompt_tokens": 78914, "seconds": 271.3} |
| (e) thinking off | pass | {"completion_tokens": 24, "answer": "A ceasefire is a temporary suspension of fighting between opposing forces, typically agreed upon to allow for negotiations or humanitarian aid."} |

## gemma4-26b-a4b-qat-uncensored-hauhaucs-balanced-mtp (2026-12-05 12:51)

Server http://localhost:1234/v1, extra_body `{"reasoning_effort": "none"}`

| Check | Result | Details |
|---|---|---|
| (a) JSON format | pass | {"attempts": 1, "seconds": 9.4, "completion_tokens": 423, "tokens_per_second": 44.9, "error": null} |
| (b) 3 parallel calls | pass | {"seconds": 17.7, "aggregate_tokens_per_second": 61.6} |
| (c) prompt cache reuse | pass | {"first_round_seconds": [20.3, 20.1, 20.2, 21.0], "second_round_seconds": [1.8, 1.9, 1.9, 1.7], "ratio": 0.09} |
| (d) ~60k-token context | pass | {"prompt_tokens": 78915, "seconds": 371.3} |
| (e) thinking off | pass | {"completion_tokens": 19, "answer": "A ceasefire is a temporary or lasting suspension of fighting between opposing forces in an armed conflict."} |

## gemma4-26b-a4b-qat-uncensored-hauhaucs-balanced-mtp (2026-12-05 12:54)

Server http://localhost:1234/v1, extra_body `{"reasoning_effort": "none"}`

| Check | Result | Details |
|---|---|---|
| (a) JSON formats | pass | {"attempts": {"PlayerReply": 1, "Adjudication": 1, "Narration": 1}, "errors": {}, "player_seconds": 10.7, "tokens_per_second": 46.0} |

## qwen3.6-35b-a3b-uncensored-hauhaucs-aggressive (2026-12-05 12:58)

Server http://localhost:1234/v1, extra_body `{"reasoning_effort": "none"}`

| Check | Result | Details |
|---|---|---|
| (a) JSON formats | pass | {"attempts": {"PlayerReply": 1, "Adjudication": 1, "Narration": 1}, "errors": {}, "player_seconds": 6.9, "tokens_per_second": 50.4} |
