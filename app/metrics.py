from typing import Dict, List
from dataclasses import dataclass, field
import time

@dataclass
class Metrics:
    """Thread-safe metrics collection."""
    
    # HTTP request metrics: {(path, status): count}
    http_requests: Dict[tuple, int] = field(default_factory=dict)
    
    # Webhook specific metrics: {result: count}
    webhook_requests: Dict[str, int] = field(default_factory=dict)
    
    # Latency buckets in ms: {bucket_threshold: count}
    request_latency_buckets: Dict[int, int] = field(
        default_factory=lambda: {100: 0, 500: 0, float('inf'): 0}
    )
    request_latency_sum: float = 0.0
    request_latency_count: int = 0
    
    def record_http_request(self, path: str, status: int) -> None:
        """Record an HTTP request."""
        key = (path, status)
        self.http_requests[key] = self.http_requests.get(key, 0) + 1
    
    def record_webhook_request(self, result: str) -> None:
        """Record a webhook request outcome."""
        self.webhook_requests[result] = self.webhook_requests.get(result, 0) + 1
    
    def record_latency(self, latency_ms: float) -> None:
        """Record request latency."""
        self.request_latency_sum += latency_ms
        self.request_latency_count += 1
        
        # Update buckets
        for threshold in [100, 500, float('inf')]:
            if latency_ms <= threshold:
                self.request_latency_buckets[threshold] += 1
    
    def to_prometheus_format(self) -> str:
        """Convert metrics to Prometheus exposition format."""
        lines = []
        
        # HTTP requests total
        for (path, status), count in self.http_requests.items():
            lines.append(
                f'http_requests_total{{path="{path}",status="{status}"}} {count}'
            )
        
        # Webhook requests total
        for result, count in self.webhook_requests.items():
            lines.append(f'webhook_requests_total{{result="{result}"}} {count}')
        
        # Request latency buckets
        for threshold, count in sorted(self.request_latency_buckets.items()):
            le = "+Inf" if threshold == float('inf') else str(int(threshold))
            lines.append(f'request_latency_ms_bucket{{le="{le}"}} {count}')
        
        lines.append(f'request_latency_ms_count {self.request_latency_count}')
        if self.request_latency_count > 0:
            avg = self.request_latency_sum / self.request_latency_count
            lines.append(f'request_latency_ms_sum {self.request_latency_sum}')
        
        return "\n".join(lines) + "\n"

# Global metrics instance
metrics = Metrics()
