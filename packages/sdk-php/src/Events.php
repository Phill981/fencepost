<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * Behaviour 5: sampled, batched, fire-and-forget reporting to
 * POST /v1/events as {"events":[...]}.
 *
 * PHP has no background thread, and classic PHP-FPM keeps nothing between
 * requests, so events are buffered in memory and sent at the end of the
 * request, after the response has gone to the client
 * (fastcgi_finish_request / litespeed_finish_request when available, via a
 * shutdown function). In a long-lived worker (RoadRunner, FrankenPHP worker
 * mode, Swoole, ReactPHP) call Client::flush() after each response: it
 * sends a batch once 50 events are queued or 5 s have passed, which is the
 * Go SDK's batching rule. record() never sends anything and never blocks;
 * the buffer is bounded (1000) and drops when full.
 *
 * Sampling: 1 allow in 10 is kept (sample_rate 10). The 1-in-10 counter is
 * an APCu counter shared by the pool when APCu is available (the 1st, 11th,
 * ... allow, as in the Go SDK); otherwise a request-local counter means
 * nothing, so each allow is kept with probability 1/10 instead, which keeps
 * the sample_rate-weighted totals unbiased.
 */
final class Events
{
    public const QUEUE_SIZE = 1000;
    public const MAX_BATCH = 50;
    public const FLUSH_INTERVAL = 5.0;
    public const ALLOW_SAMPLING = 10;
    /** End-of-request posts hold the worker, so the budget is shorter than Go's 5 s. */
    public const POST_TIMEOUT = 2.0;
    private const APCU_COUNTER = 'fencepost:v1:allow_n';

    /** @var list<array<string, mixed>> */
    private array $queue = [];
    private float $lastFlush;
    private int $allowN = 0;
    /** @var callable(): ?string */
    private $jwt;
    /** @var callable(): float */
    private $clock;
    /** @var (callable(): bool)|null */
    private $sampler;

    /**
     * @param callable(): ?string $jwt
     * @param callable(): float $clock
     * @param (callable(): bool)|null $sampler decides whether one plain allow is kept; null = APCu counter, else random
     */
    public function __construct(
        private string $apiUrl,
        private Transport $transport,
        callable $jwt,
        callable $clock,
        private float $interval = self::FLUSH_INTERVAL,
        ?callable $sampler = null,
        private bool $apcu = false,
    ) {
        $this->jwt = $jwt;
        $this->clock = $clock;
        $this->sampler = $sampler;
        if ($this->interval <= 0) {
            $this->interval = self::FLUSH_INTERVAL;
        }
        $this->lastFlush = ($this->clock)();
    }

    /**
     * Queues an event (fields in wire order). Every non-allow, every flagged
     * allow and every charged allow is kept.
     *
     * @param array<string, mixed> $event
     */
    public function record(array $event): void
    {
        try {
            $event['sample_rate'] = 1;
            $charged = ($event['charged'] ?? null) === true;
            if (($event['verdict'] ?? '') === 'allow' && empty($event['flagged']) && !$charged) {
                if (!$this->keepAllow()) {
                    return;
                }
                // This kept row stands for the ALLOW_SAMPLING allows it was drawn from.
                $event['sample_rate'] = self::ALLOW_SAMPLING;
            }
            if (count($this->queue) >= self::QUEUE_SIZE) {
                return; // full: drop rather than grow without bound
            }
            $this->queue[] = $event;
        } catch (\Throwable) {
        }
    }

    private function keepAllow(): bool
    {
        if ($this->sampler !== null) {
            return (bool) ($this->sampler)();
        }
        if ($this->apcu) {
            $ok = false;
            @apcu_add(self::APCU_COUNTER, 0);
            $n = @apcu_inc(self::APCU_COUNTER, 1, $ok);
            if ($ok && is_int($n)) {
                return $n % self::ALLOW_SAMPLING === 1;
            }
        }
        return random_int(1, self::ALLOW_SAMPLING) === 1;
    }

    public function pending(): int
    {
        return count($this->queue);
    }

    /**
     * Sends queued events. Without $force only when a batch is due (50
     * queued, or 5 s since the last flush); with $force everything queued.
     */
    public function flush(bool $force = false): void
    {
        try {
            $now = ($this->clock)();
            $due = count($this->queue) >= self::MAX_BATCH || $now - $this->lastFlush >= $this->interval;
            if (!$force && !$due) {
                return;
            }
            $this->lastFlush = $now;
            while ($this->queue !== []) {
                if (!$force && count($this->queue) < self::MAX_BATCH && !$due) {
                    break;
                }
                $batch = array_splice($this->queue, 0, self::MAX_BATCH);
                $this->post($batch);
                $due = false;
            }
        } catch (\Throwable) {
        }
    }

    /** @param list<array<string, mixed>> $batch */
    private function post(array $batch): void
    {
        $jwt = ($this->jwt)();
        if ($jwt === null || $jwt === '') {
            return; // no license: drop silently
        }
        $body = json_encode(['events' => $batch], JSON_UNESCAPED_SLASHES | JSON_INVALID_UTF8_SUBSTITUTE);
        if ($body === false) {
            return;
        }
        $this->transport->request('POST', $this->apiUrl . '/v1/events', [
            'Authorization' => 'Bearer ' . $jwt,
            'Content-Type' => 'application/json',
        ], $body, self::POST_TIMEOUT, 4096);
    }
}
