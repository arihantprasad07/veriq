from scripts.cost_model import estimate

def test_sample_cost_model_operation_counts():
    result = estimate(attendees=500, scans=600, requests_per_scan=1, dashboard_polls=180, overrides=5)
    assert result["api_gateway_requests"] == 1466
    assert result["lambda_invocations"] == 1527
    assert result["dynamodb_read_operations"] == 1561
    assert result["dynamodb_write_operations"] == 5015
    assert result["dynamodb_stored_items"] == 2212
    assert result["kms_generate_mac"] == 500
    assert result["kms_verify_mac"] == 600
