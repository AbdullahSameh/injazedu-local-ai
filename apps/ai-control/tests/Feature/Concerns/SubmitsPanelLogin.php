<?php

namespace Tests\Feature\Concerns;

use App\Filament\Auth\Login;
use App\Models\User;
use Filament\Auth\MultiFactor\App\AppAuthentication;
use Livewire\Livewire;

trait SubmitsPanelLogin
{
    private function incorrectCode(User $user): string
    {
        $app = AppAuthentication::make();
        do {
            $code = (string) random_int(100000, 999999);
        } while ($app->verifyCode($code, $app->getSecret($user)));

        return $code;
    }

    // Livewire::test replaces server variables on each update. Submit a real signed
    // login snapshot so both REMOTE_ADDR and the panel middleware reach authenticate().
    private function submitLogin(string $panel, string $email, string $password, string $ip): array
    {
        $this->withServerVariables(['REMOTE_ADDR' => $ip]);
        $html = $this->get("/$panel/login")->assertOk()->getContent();
        preg_match_all('/wire:snapshot="([^"]+)"/', $html, $matches);
        foreach ($matches[1] as $encoded) {
            $snapshot = htmlspecialchars_decode($encoded, ENT_QUOTES);
            $memo = json_decode($snapshot, true, flags: JSON_THROW_ON_ERROR)['memo'];
            if (app('livewire.factory')->resolveComponentClass($memo['name']) !== Login::class) {
                continue;
            }

            Livewire::flushState();
            $response = $this->postJson(Livewire::getUpdateUri(), [
                'components' => [[
                    'snapshot' => $snapshot,
                    'updates' => ['data.email' => $email, 'data.password' => $password],
                    'calls' => [['method' => 'authenticate', 'params' => [], 'path' => '']],
                ]],
            ], ['X-Livewire' => 'true'])->assertOk();

            return json_decode($response->json('components.0.snapshot'), true, flags: JSON_THROW_ON_ERROR)['memo']['errors'] ?? [];
        }

        $this->fail('Missing sign-in snapshot.');
    }
}
