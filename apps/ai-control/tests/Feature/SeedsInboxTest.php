<?php

namespace Tests\Feature;

use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsInbox;
use Tests\Support\SignsIn;
use Tests\TestCase;

/** CM-M3 T1702: the rows that the inbox's tests stand on are rows that the database takes, and mean what their names say. */
class SeedsInboxTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsInbox;
    use SignsIn;

    public function test_each_kind_of_row_can_be_made(): void
    {
        Storage::fake('media');
        $tenant = $this->tenant('leakage-two');
        $manager = $this->managerOf($tenant);
        $agent = User::factory()->create();
        $this->addMember($tenant, $agent);
        $number = $this->number($manager, $tenant, $this->connectedAccount($manager, $tenant, $this->app_($tenant, $manager)));
        $this->inOrganisation($tenant);

        $talk = $this->talk($number, ago: 600, holder: $agent);
        $this->talk($number, ago: 90_000, name: null, status: 'resolved');
        $conversation = DB::table('conversations')->find($talk['conversation']);
        $this->assertSame([$agent->id, 'open'], [$conversation->assignee_user_id, $conversation->status]);

        $late = $this->wrote($talk, ago: 500, received: 5);
        $row = DB::table('messages')->find($late);
        $this->assertTrue($row->received_at > $row->provider_ts);

        foreach (['queued', 'sending', 'accepted', 'rejected', 'blocked', 'unknown', 'cancelled'] as $state) {
            $id = $this->replied($talk, $agent, $state);
            $this->assertSame($state, DB::table('outbound_messages')->where('id', $id)->value('send_state'));
            $this->assertSame($state === 'accepted' ? 1 : 0, DB::table('messages')->where('outbound_message_id', $id)->count());
        }
        $this->assertSame('system', DB::table('outbound_messages')->where('id', $this->replied($talk, null))->value('origin'));

        $this->noted($talk, $agent);
        $this->assertSame($this->labelled($talk, $agent), $this->labelled($this->talk($number), $agent));

        $verdict = fn (): ?string => DB::selectOne("SELECT action FROM contact_consent_state(?, ?, ?) WHERE purpose = 'marketing'", [
            $tenant->id, $talk['contact'], $number->id,
        ])?->action;
        $this->assertNull($verdict());
        $this->said($talk, 'opt_in', recordedBy: $agent, ago: 50);
        $this->assertSame('opt_in', $verdict());
        $this->said($talk);
        $this->assertSame('opt_out', $verdict());

        $file = $this->sentFile($talk, content: "\x89PNG\r\n\x1a\nplanted", fileName: 'planted.png');
        $stored = DB::table('message_attachments')->find($file['attachment']);
        $this->assertSame("\x89PNG\r\n\x1a\nplanted", Storage::disk('media')->get($stored->storage_key));
        $this->assertNull(DB::table('message_attachments')->find($this->sentFile($talk, state: 'pending')['attachment'])->storage_key);
    }
}
