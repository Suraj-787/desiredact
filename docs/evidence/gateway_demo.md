(.venv) suraj@Surajs-MacBook-Air NLP_Project % curl http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" -H "X-Session-Id: test1" \
  -d '{"messages":[{"role":"user","content":"My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank. Write a 2-line refund request that includes both."}]}'
{"id":"chatcmpl-f8b470fd-094e-4f8a-8ebc-590199ee1f7e","object":"chat.completion","created":1796672597,"model":"openai/gpt-oss-120b","choices":[{"index":0,"message":{"role":"assistant","content":"Refund request: PAN ABCPK1234F, UPI ritvik@okhdfcbank.  \nPlease process the refund at the earliest."},"logprobs":null,"finish_reason":"stop"}],"usage":{"queue_time":0.370118788,"prompt_tokens":100,"prompt_time":0.003998456,"completion_tokens":436,"completion_time":0.908202459,"total_tokens":536,"total_time":0.912200915,"completion_tokens_details":{"reasoning_tokens":399}},"usage_breakdown":null,"system_fingerprint":"fp_b1dd3e7a63","x_groq":{"id":"req_01m990gaccefbty61qtvwam4pb","seed":1769125372},"service_tier":"on_demand","desiredact":{"session_id":"test1","sent":["[PAN_1]","[UPI_1]"],"restored":["[PAN_1]","[UPI_1]"],"missing":[],"unknown":[]}}%                     
(.venv) suraj@Surajs-MacBook-Air NLP_Project % curl -N http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" -H "X-Session-Id: test2" \
  -d '{"stream":true,"messages":[{"role":"user","content":"My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank. Write a 2-line refund request that includes both."}]}'
data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672605, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "logprobs": null, "finish_reason": null}], "x_groq": {"id": "req_01m990gkbqeypb1sctefaw15p8", "seed": 1001595166}}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": "Kind"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": "ly"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " process"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " my"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " refund"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " and"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " credit"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " it"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " to"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " "}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": "PAN "}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": ""}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": ""}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": ""}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": ""}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": "ABCPK1234F."}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": "  \n"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": "Please"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " also"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " transfer"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " the"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " amount"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " to"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " my"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " "}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": ""}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": "UPI ID"}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": " "}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": ""}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": ""}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": ""}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": ""}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": ""}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {"content": "ritvik@okhdfcbank."}, "logprobs": null, "finish_reason": null}]}

data: {"id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "object": "chat.completion.chunk", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [{"index": 0, "delta": {}, "logprobs": null, "finish_reason": "stop"}], "x_groq": {"id": "req_01m990gkbqeypb1sctefaw15p8", "usage": {"queue_time": 0.122195779, "prompt_tokens": 100, "prompt_time": 0.035999109, "completion_tokens": 402, "completion_time": 0.855774356, "total_tokens": 502, "total_time": 0.891773465, "completion_tokens_details": {"reasoning_tokens": 359}}}, "usage": {"queue_time": 0.122195779, "prompt_tokens": 100, "prompt_time": 0.035999109, "completion_tokens": 402, "completion_time": 0.855774356, "total_tokens": 502, "total_time": 0.891773465, "completion_tokens_details": {"reasoning_tokens": 359}}}

data: {"object": "chat.completion.chunk", "id": "chatcmpl-0eb24b4f-61ce-4ac3-a4d6-f90b0c8da35e", "created": 1796672606, "model": "openai/gpt-oss-120b", "system_fingerprint": "fp_69dbc96c74", "choices": [], "desiredact": {"session_id": "test2", "sent": ["[PAN_1]", "[UPI_1]"], "restored": ["[PAN_1]", "[UPI_1]"], "missing": [], "unknown": []}}

data: [DONE]

(.venv) suraj@Surajs-MacBook-Air NLP_Project % 