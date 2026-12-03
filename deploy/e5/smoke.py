"""Exercise the real model through the OpenAI client against a running private endpoint."""

import math
import sys

from openai import BadRequestError, OpenAI, UnprocessableEntityError

MODEL = "intfloat/multilingual-e5-small"


def main(base_url: str) -> None:
    with OpenAI(base_url=base_url, api_key="local-test", timeout=15, max_retries=0) as client:
        response = client.embeddings.create(model=MODEL, encoding_format="float", input=[
            "query: 驗收數量與請款數量不同，現在可以匯款嗎？",
            "passage: 發票和收貨驗收數量不符時暫停付款，完成三方比對後再處理。",
            "passage: 週末山區有局部短暫陣雨，午後氣溫下降。",
        ])
        assert response.model == MODEL
        assert [item.index for item in response.data] == [0, 1, 2]
        query, related, unrelated = (item.embedding for item in response.data)
        for vector in (query, related, unrelated):
            assert len(vector) == 384 and math.isclose(math.hypot(*vector), 1, abs_tol=1e-5)
        assert sum(a*b for a, b in zip(query, related, strict=True)) > sum(
            a*b for a, b in zip(query, unrelated, strict=True)
        )
        try:
            client.embeddings.create(model="unexpected-model", encoding_format="float", input="query: test")
        except (BadRequestError, UnprocessableEntityError):
            pass
        else:
            raise AssertionError("The endpoint accepted an unsupported model")
    print("PASS: ordered 384-dimensional E5 vectors, semantic ranking and invalid-model rejection")


if __name__ == "__main__":
    main(sys.argv[1])
