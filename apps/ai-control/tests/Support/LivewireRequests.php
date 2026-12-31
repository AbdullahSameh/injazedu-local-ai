<?php

namespace Tests\Support;

use Illuminate\Testing\TestResponse;
use Livewire\Livewire;

/**
 * Real Livewire update requests, so the panel's middleware, canAccess() and policies all run (PF-M3.1 T927-T928).
 * A snapshot is taken as one person and replayed as another, which is what a forged update is.
 */
trait LivewireRequests
{
    /** Mount through Filament so Livewire records the real tenant route in the signed memo. */
    private function snapshotAt(string $path, ?string $component = null): array
    {
        $html = $this->get($path)->assertOk()->getContent();
        preg_match_all('/wire:snapshot="([^"]+)"/', $html, $matches);
        foreach ($matches[1] as $encoded) {
            $snapshot = json_decode(htmlspecialchars_decode($encoded, ENT_QUOTES), true, flags: JSON_THROW_ON_ERROR);
            if ($component === null || app('livewire.factory')->resolveComponentClass($snapshot['memo']['name']) === $component) {
                return $snapshot;
            }
        }

        $this->fail("Missing snapshot for {$path}.");
    }

    private function updateWith(array $snapshot, string $method = '', array $params = [], array $updates = []): TestResponse
    {
        Livewire::flushState();

        return $this->postJson(Livewire::getUpdateUri(), [
            'components' => [[
                'snapshot' => json_encode($snapshot, JSON_THROW_ON_ERROR),
                'updates' => $updates,
                'calls' => $method === '' ? [] : [['path' => '', 'method' => $method, 'params' => $params]],
            ]],
        ], ['X-Livewire' => 'true']);
    }
}
