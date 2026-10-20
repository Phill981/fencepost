<?php

declare(strict_types=1);

namespace Fencepost\Tests;

use Fencepost\License;
use Fencepost\Store\MemoryStore;

final class KeepAliveTest extends TestCase
{
    public function testKeepAliveSendsAHeartbeatWithTheLicenseJwt(): void
    {
        $c = $this->client();
        self::assertTrue($c->keepAlive());
        self::assertSame(1, $this->api->counts['heartbeat'] ?? 0);
        self::assertSame(1, $this->api->counts['license']);
        self::assertTrue($c->keepAlive());
        self::assertSame(2, $this->api->counts['heartbeat']);
        self::assertSame(1, $this->api->counts['license'], 'the stored license is reused');
    }

    public function testKeepAliveFailsSilently(): void
    {
        $this->api->down = true;
        self::assertFalse($this->client()->keepAlive());
        $this->api->throws = true;
        self::assertFalse($this->client()->keepAlive());
    }

    public function testKeepAliveIsANoopWithoutKeyOrInModeOff(): void
    {
        self::assertFalse($this->client(['key' => ''])->keepAlive());
        self::assertFalse($this->client(['mode' => 'off'])->keepAlive());
        self::assertSame(0, $this->api->calls());
    }

    public function testInlineRetryWithoutLicenseBacksOff(): void
    {
        foreach ([60, 120, 240, 300, 300] as $failures => $want) {
            for ($i = 0; $i < 20; $i++) {
                $d = License::retryDelay($failures);
                self::assertGreaterThanOrEqual($want * 0.8, $d);
                self::assertLessThanOrEqual($want * 1.2, $d);
            }
        }
        $this->api->down = true;
        $store = new MemoryStore();
        $c = $this->client(['store' => $store]);
        $c->decide($this->req('GET', '/', self::BROWSER_UA));
        $c->onShutdown();
        self::assertSame(2, $this->api->counts['license'], 'inline attempt plus the end-of-request retry');
        $this->now += 70; // the second failure backs off 96-144 s
        $this->client(['store' => $store])->decide($this->req('GET', '/', self::BROWSER_UA));
        self::assertSame(2, $this->api->counts['license']);
        $this->now += 80;
        $this->client(['store' => $store])->decide($this->req('GET', '/', self::BROWSER_UA));
        self::assertSame(3, $this->api->counts['license']);
    }
}
