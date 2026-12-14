# 부록 C. 입력·출력 메시지 예시

- 현재 구현의 메시지 구조이며 확정된 규격이 아니다. 응답 서명, 선언 주체 인증, 잠정 연결 K의 근거 형식은 포함하지 않는다.
- 입력: 조회처별 관계 응답. `works` 긍정 목록, `not_works` 명시적 부정 목록, `closed_list` 목록 완전성 선언(`scope` 선언 범위, 선택적 `valid_from`·`valid_until`), `claimants` 전달 주장의 원 주장 주체.
- 출력: `S` {status, reasons, F(조회처별 미처리 기록)}, `V` {저작물: 상태}, `A` 알림 목록, `T` 대표 상태, `C` 수집한 원 주장(조회처별 positive, negative, completeness_declarations, claimants), `K` 잠정 연결(현재 빈 목록).
- 질의는 모두 `MICP:WORK:ISRC:R`(녹음물 R의 저작물 조회)이며, 각 예시는 부록 A의 같은 ID 시나리오를 실행한 실제 출력이다.
- 재현: `python -B -X utf8 tests/report_unit.py`

## C.1 정상(확인) (시나리오 S1)

입력(조회처별 응답)

```json
{
  "P1": {
    "type": "answer",
    "works": [
      "W1",
      "W2"
    ],
    "not_works": [],
    "closed_list": {
      "complete": true,
      "scope": {
        "subject": "R",
        "predicate": "embodies",
        "context": {}
      }
    }
  },
  "P2": {
    "type": "answer",
    "works": [
      "W1",
      "W2"
    ],
    "not_works": [],
    "closed_list": {
      "complete": true,
      "scope": {
        "subject": "R",
        "predicate": "embodies",
        "context": {}
      }
    }
  }
}
```

출력(Resolver 응답)

```json
{
  "S": {
    "status": "complete",
    "reasons": [],
    "F": []
  },
  "V": {
    "W1": "confirmed",
    "W2": "confirmed"
  },
  "A": [],
  "T": "confirmed",
  "C": {
    "positive": {
      "P1": [
        "W1",
        "W2"
      ],
      "P2": [
        "W1",
        "W2"
      ]
    },
    "negative": {
      "P1": [],
      "P2": []
    },
    "completeness_declarations": {
      "P1": {
        "complete": true,
        "scope": {
          "subject": "R",
          "predicate": "embodies",
          "context": {}
        }
      },
      "P2": {
        "complete": true,
        "scope": {
          "subject": "R",
          "predicate": "embodies",
          "context": {}
        }
      }
    }
  },
  "K": []
}
```

## C.2 관계 충돌 (시나리오 S10)

입력(조회처별 응답)

```json
{
  "P1": {
    "type": "answer",
    "works": [],
    "not_works": [
      "W1"
    ]
  },
  "P2": {
    "type": "answer",
    "works": [
      "W1"
    ],
    "not_works": []
  }
}
```

출력(Resolver 응답)

```json
{
  "S": {
    "status": "complete",
    "reasons": [],
    "F": []
  },
  "V": {
    "W1": "relation_conflict"
  },
  "A": [],
  "T": "relation_conflict",
  "C": {
    "positive": {
      "P1": [],
      "P2": [
        "W1"
      ]
    },
    "negative": {
      "P1": [
        "W1"
      ],
      "P2": []
    }
  },
  "K": []
}
```

## C.3 조회 미완료 (시나리오 X12)

입력(조회처별 응답)

```json
{
  "P1": {
    "type": "answer",
    "works": [
      "W1"
    ],
    "not_works": []
  },
  "P2": {
    "type": "error",
    "code": "upstream_unavailable"
  }
}
```

출력(Resolver 응답)

```json
{
  "S": {
    "status": "partial",
    "reasons": [
      "upstream_unavailable"
    ],
    "F": [
      {
        "provider": "P2",
        "item": "recording",
        "code": "upstream_unavailable"
      },
      {
        "provider": "P2",
        "item": "embodies",
        "code": "upstream_unavailable"
      }
    ]
  },
  "V": {
    "W1": "single_source"
  },
  "A": [],
  "T": "single_source",
  "C": {
    "positive": {
      "P1": [
        "W1"
      ]
    },
    "negative": {
      "P1": []
    }
  },
  "K": []
}
```

## C.4 판정 대상 식별 불가(유보) (시나리오 X1)

입력(조회처별 응답)

```json
{
  "P1": {
    "type": "answer",
    "works": [],
    "not_works": [
      "W1"
    ]
  },
  "P2": {
    "type": "answer",
    "works": [
      "W1"
    ],
    "not_works": []
  }
}
```

출력(Resolver 응답)

```json
{
  "S": {
    "status": "complete",
    "reasons": [],
    "F": []
  },
  "V": {},
  "A": [
    "deferred"
  ],
  "T": "deferred",
  "C": {
    "positive": {
      "P1": [],
      "P2": [
        "W1"
      ]
    },
    "negative": {
      "P1": [
        "W1"
      ],
      "P2": []
    }
  },
  "K": []
}
```

## C.5 복합 상태 (시나리오 X15)

입력(조회처별 응답)

```json
{
  "P1": {
    "type": "answer",
    "works": [
      "W1"
    ],
    "not_works": []
  },
  "P2": {
    "type": "answer",
    "works": [
      "W2"
    ],
    "not_works": []
  },
  "P3": {
    "type": "answer",
    "works": [],
    "not_works": [
      "W1"
    ]
  },
  "P4": {
    "type": "error",
    "code": "upstream_unavailable"
  }
}
```

출력(Resolver 응답)

```json
{
  "S": {
    "status": "partial",
    "reasons": [
      "upstream_unavailable"
    ],
    "F": [
      {
        "provider": "P4",
        "item": "recording",
        "code": "upstream_unavailable"
      },
      {
        "provider": "P4",
        "item": "embodies",
        "code": "upstream_unavailable"
      }
    ]
  },
  "V": {
    "W1": "relation_conflict",
    "W2": "single_source"
  },
  "A": [
    "divergent"
  ],
  "T": "relation_conflict",
  "C": {
    "positive": {
      "P1": [
        "W1"
      ],
      "P2": [
        "W2"
      ],
      "P3": []
    },
    "negative": {
      "P1": [],
      "P2": [],
      "P3": [
        "W1"
      ]
    }
  },
  "K": []
}
```

## C.6 중복 전달 (시나리오 X9)

입력(조회처별 응답)

```json
{
  "P1": {
    "type": "answer",
    "works": [
      "W1"
    ],
    "not_works": []
  },
  "P2": {
    "type": "answer",
    "works": [
      "W1"
    ],
    "not_works": [],
    "claimants": {
      "W1": "P1"
    }
  },
  "P3": {
    "type": "answer",
    "works": [
      "W1"
    ],
    "not_works": []
  }
}
```

출력(Resolver 응답)

```json
{
  "S": {
    "status": "complete",
    "reasons": [],
    "F": []
  },
  "V": {
    "W1": "confirmed"
  },
  "A": [],
  "T": "confirmed",
  "C": {
    "positive": {
      "P1": [
        "W1"
      ],
      "P2": [
        "W1"
      ],
      "P3": [
        "W1"
      ]
    },
    "negative": {
      "P1": [],
      "P2": [],
      "P3": []
    },
    "claimants": {
      "P2": {
        "W1": "P1"
      }
    }
  },
  "K": []
}
```
