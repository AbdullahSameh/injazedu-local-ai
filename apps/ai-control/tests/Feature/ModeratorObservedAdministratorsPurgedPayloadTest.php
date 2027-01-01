<?php

namespace Tests\Feature;

use App\Filament\Resources\Moderators\Schemas\ModeratorForm;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use ReflectionMethod;
use Tests\TestCase;

class ModeratorObservedAdministratorsPurgedPayloadTest extends TestCase
{
    use DatabaseTransactions;

    public function test_a_removed_membership_payload_contributes_no_administrator(): void
    {
        $this->assertStringStartsWith('injaz_ai_test', DB::connection()->getDatabaseName());
        $reader = new ReflectionMethod(ModeratorForm::class, 'observedAdministratorTgUserIds');
        $before = $reader->invoke(null);
        $botId = random_int(10_000_000, 2_000_000_000);
        $administrator = random_int(2_000_000_001, 4_000_000_000);
        $this->assertNotContains($administrator, $before);

        // v1 preserves membership events. Exercise the reader with a missing capture anyway.
        DB::table('telegram_updates')->insert([
            [
                'bot_id' => $botId,
                'update_id' => 1,
                'update_type' => 'chat_member',
                'payload' => null,
                'payload_purged_at' => now(),
            ],
            [
                'bot_id' => $botId,
                'update_id' => 2,
                'update_type' => 'chat_member',
                'payload' => json_encode(['chat_member' => ['new_chat_member' => [
                    'status' => 'administrator',
                    'user' => ['id' => $administrator],
                ]]], JSON_THROW_ON_ERROR),
                'payload_purged_at' => null,
            ],
        ]);

        $this->assertEqualsCanonicalizing([...$before, $administrator], $reader->invoke(null));
    }
}
