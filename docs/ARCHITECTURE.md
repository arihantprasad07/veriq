# VerIQ architecture

```mermaid
flowchart LR
  subgraph Internet[Public internet]
    Browser[Scanner or organizer browser]
  end
  subgraph Edge[Edge boundary]
    WAF[Optional CloudFront WAF]
    CF[CloudFront distribution]
  end
  subgraph AuthAPI[Authenticated API boundary]
    API[API Gateway HTTP API<br/>Cognito JWT authorizer and throttling]
    Register[Register Lambda]
    Checkin[Check-in Lambda]
    Other[Lookup, roster, stats, audit, override Lambdas]
  end
  subgraph DataKeys[Data and keys boundary]
    S3[Private S3 static site]
    DDB[(DynamoDB table)]
    KMS[KMS HMAC key]
    Cognito[Cognito user pool]
  end
  subgraph Events[Asynchronous event boundary]
    Stream[DynamoDB Streams]
    Notify[Notifier Lambda]
    SES[SES]
    SNS[SNS topic]
    DLQ[SQS dead-letter queue]
  end
  subgraph Observe[Observability]
    CW[CloudWatch metrics and logs]
    Alarm[BadScans, DLQ, and Lambda error alarms]
    CT[CloudTrail KMS events]
  end

  Browser -->|static requests| CF
  CF -->|default behavior| S3
  Browser -->|/api/* with Authorization| CF
  WAF -. optional .-> CF
  CF -->|cache disabled; auth forwarded| API
  API -->|JWT validation| Cognito
  API --> Register
  API --> Checkin
  API --> Other
  Register -->|GenerateMac| KMS
  Checkin -->|VerifyMac| KMS
  Register -->|transaction writes| DDB
  Checkin -->|conditional transaction| DDB
  Other --> DDB
  DDB --> Stream
  Stream --> Notify
  Notify --> SES
  Notify --> SNS
  Notify -->|failed records| DLQ
  Register -->|structured logs| CW
  Checkin -->|EMF BadScans| CW
  Other -->|structured logs| CW
  CW --> Alarm --> SNS
  KMS --> CT

  classDef boundary fill:#f6f8fb,stroke:#52647b,stroke-dasharray:4 3;
  class Internet,Edge,AuthAPI,DataKeys,Events,Observe boundary;
```

IAM permissions apply to Lambda execution roles for DynamoDB, KMS, SES, SNS, and SQS calls. CloudFront uses Origin Access Control to read the private S3 bucket. API Gateway validates JWTs before invoking protected routes. The optional WAF is not enabled by default; it has a fixed monthly fee and must be created in us-east-1.

| Local demo component | AWS implementation |
| --- | --- |
| `local/server.py` threaded HTTP adapter | API Gateway HTTP API plus Lambda functions |
| moto in-memory DynamoDB-compatible store | DynamoDB table and GSIs |
| `LocalSigner` HMAC | KMS HMAC key; key material stays in KMS |
| Notification thread and in-memory dead-letter list | DynamoDB Streams, notifier Lambda, and SQS DLQ |
| Local fake login | Cognito user pool and Scanner/Organizer groups |
