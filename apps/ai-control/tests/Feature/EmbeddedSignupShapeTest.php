<?php

namespace Tests\Feature;

use App\Models\ChannelNumber;
use App\Models\ChannelToken;
use App\Models\VaultSecret;
use App\Models\WhatsappAccount;
use App\Models\WhatsappConnection;
use App\Services\MetaAppService;
use App\Support\Vault;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/**
 * PF-M4b T1443 (SC-1414; spec "Ready for Embedded Signup"): what Meta's pop-up returns has a place, although no person typed it.
 * The rows below name nobody, and the same rules hold them: the foreign keys to the app's access, the vault and the confirmation.
 * PF-M9 builds the way in.
 *
 * Amended by CM-M2 (2026-12-30), T1523: the confirmation is Meta's answer to the token, and the numbers come from Meta's list.
 * Only then does the account take a number (D-CM-79).
 */
class EmbeddedSignupShapeTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use UsesTenancyFixtures;

    public function test_each_thing_that_embedded_signup_returns_is_stored_without_a_person(): void
    {
        $this->watchTheVault();
        $tenant = $this->tenant('leakage-two');
        $superAdmin = $this->superAdmin();
        $app = $this->app_(null, $superAdmin, 'Shared');
        app(MetaAppService::class)->give($superAdmin, $app, $tenant);
        // The code is exchanged with the app secret, which the worker can open.
        $secret = VaultSecret::where('app_id', $app->id)->sole();
        $this->assertArrayHasKey('worker', $this->openedOf($secret->id));

        // An access token per customer and app.
        $place = new ChannelToken;
        $place->tenant_id = $tenant->id;
        $place->app_id = $app->id;
        $place->saveOrFail();
        $token = new VaultSecret;
        $token->tenant_id = $tenant->id;
        $token->kind = Vault::ACCESS_TOKEN;
        $token->token_id = $place->id;
        $token->fingerprint = Vault::fingerprint('returned-token');
        $token->saveOrFail();
        Vault::store($token, 'returned-token');
        $this->assertSame(['worker' => 'returned-token'], $this->openedOf($token->id));

        // One or several account IDs, each with its phone numbers. Meta's answer is the proof of who owns them.
        foreach ([$this->metaId(), $this->metaId()] as $wabaId) {
            $account = new WhatsappAccount;
            $account->tenant_id = $tenant->id;
            $account->waba_id = $wabaId;
            $account->name = 'Returned by Meta';
            $account->saveOrFail();
            $connection = new WhatsappConnection;
            $connection->tenant_id = $tenant->id;
            $connection->whatsapp_account_id = $account->id;
            $connection->app_id = $app->id;
            $connection->token_id = $place->id;
            $connection->for_sending = true;
            $connection->saveOrFail();
            $this->metaAnswers($account);
            WhatsappAccount::whereKey($account->id)->update(['confirmed_at' => DB::raw('now()'), 'confirmed_by' => 'meta']);
            $number = new ChannelNumber;
            $number->tenant_id = $tenant->id;
            $number->provider = ChannelNumber::PROVIDER;
            $number->external_id = $this->metaLists($account);
            $number->display_name = 'Returned by Meta';
            $number->whatsapp_account_id = $account->id;
            $number->account_in_use = $account->refresh()->in_use;
            $number->saveOrFail();

            $ready = DB::table('channel_readiness')->where('channel_account_id', $number->id)->sole();
            $this->assertSame([true, true, true, true, true, true, $token->id, $app->id], [
                $ready->account_in_use, $ready->account_confirmed, $ready->number_confirmed, $ready->registered, $ready->app_in_use,
                $ready->app_secret_set, $ready->token_secret_id, $ready->app_id,
            ]);
        }
        // News that an account was added or removed names no number: `test_dispatch_inbound.py` sorts it by the account.
        $this->assertSame(2, WhatsappAccount::where('tenant_id', $tenant->id)->where('confirmed_by', 'meta')->count());
    }
}
