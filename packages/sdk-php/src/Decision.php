<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * The outcome for one request. Client::decide() never throws: every
 * internal failure yields an allow decision (fail-open).
 */
final class Decision
{
    public const SOURCE_FASTPATH = 'fastpath';
    public const SOURCE_CACHE = 'cache';
    public const SOURCE_API = 'api';
    public const SOURCE_ERROR = 'error';
    public const SOURCE_NOOP = 'noop';
    public const SOURCE_BYPASS = 'bypass';
    /** Mode "off": the SDK did nothing. */
    public const SOURCE_OFF = 'off';

    /**
     * @param string $verdict allow | limit | cache | tarpit | block
     * @param string $mode effective mode: the decision API's, else the configured one
     * @param bool $enforced whether $plan reflects enforcement (never in monitor mode)
     * @param bool $flagged onError "allow-flagged" kicked in
     * @param bool|null $charged pay-per-crawl (beta): null unless a charge
     *        decision; true for a charged allow, false for a payment demand or a would-charge
     */
    public function __construct(
        public string $verdict,
        public string $requestId,
        public string $mode,
        public bool $enforced,
        public string $source,
        public Plan $plan,
        public int $score = 0,
        public string $family = '',
        public bool $verified = false,
        public int $ttl = 0,
        public string $reason = '',
        public bool $flagged = false,
        public ?bool $charged = null,
    ) {
    }

    public function isRespond(): bool
    {
        return $this->plan->kind === Plan::KIND_RESPOND;
    }
}
