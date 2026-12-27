<?php

namespace Tests\Feature;

use App\Models\MessageAttachment;
use App\Models\Tenant;
use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Gate;
use Illuminate\Support\Facades\Storage;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\Feature\Concerns\AllowAttachmentsForTests;
use Tests\Feature\Concerns\SeedsAttachments;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/**
 * PF-M4a (FR-1320, FR-1321, SC-1309; specs/021 contracts/media-store.md R): who gets a customer's file, and how it
 * comes. The other organisation's file by its number is in `LeakageApplicationTest`.
 */
class AttachmentDownloadTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsAttachments;
    use UsesTenancyFixtures;

    private Tenant $organisation;

    protected function setUp(): void
    {
        parent::setUp();
        $this->organisation = $this->tenant();
        $this->emptyAttachments();
    }

    private function signedIn(string $role = 'agent', bool $allowed = false): User
    {
        $user = User::factory()->create();
        $this->addMember($this->organisation, $user, $role);
        $this->setRolePermission($this->organisation, $role, $this->probeKey(), $allowed);
        $this->actingAs($user);

        return $user;
    }

    /** CM-M3's rule, with a permission that exists today, and a person who has it. */
    private function allowed(): void
    {
        Gate::policy(MessageAttachment::class, AllowAttachmentsForTests::class);
        $this->signedIn(allowed: true);
    }

    private function address(int|string $id, string $organisation = 'injazedu'): string
    {
        return "/admin/{$organisation}/attachments/{$id}";
    }

    public function test_the_file_comes_as_a_download_with_every_header(): void
    {
        $this->allowed();
        $content = "\xFF\xD8".str_repeat('photo', 100_000);
        $id = $this->attachment($this->organisation, $content);

        $response = $this->get($this->address($id))->assertOk();
        $this->assertSame($content, $response->streamedContent());
        $response->assertHeader('Content-Disposition', "attachment; filename=attachment-{$id}.jpg");
        $response->assertHeader('Content-Type', 'application/octet-stream');
        $response->assertHeader('X-Content-Type-Options', 'nosniff');
        $response->assertHeader('Content-Security-Policy', "sandbox; default-src 'none'");
        $response->assertHeader('Cache-Control', 'no-store, private');
        $response->assertHeader('Content-Length', (string) strlen($content));
    }

    public static function types(): array
    {
        return [
            ['image/png', 'png'], ['image/webp', 'webp'], ['application/pdf', 'pdf'], ['audio/ogg; codecs=opus', 'ogg'],
            ['audio/mpeg', 'mp3'], ['video/mp4', 'mp4'], ['IMAGE/JPEG', 'jpg'],
            ['text/html', 'bin'], ['image/svg+xml', 'bin'], ['application/javascript', 'bin'], ['', 'bin'], [null, 'bin'],
            ["image/png\r\nX-Evil: 1", 'bin'], ['../../x.html', 'bin'],
        ];
    }

    #[DataProvider('types')]
    public function test_the_name_comes_from_a_short_list(?string $type, string $extension): void
    {
        $this->allowed();
        $id = $this->attachment($this->organisation, '<script>alert(1)</script>', ['mime_type' => $type]);

        $this->get($this->address($id))->assertOk()
            ->assertHeader('Content-Disposition', "attachment; filename=attachment-{$id}.{$extension}")
            ->assertHeader('Content-Type', 'application/octet-stream');
    }

    /** R3: today's policy, with the permission that the tests' policy asks for. */
    public function test_today_nobody_may_download(): void
    {
        $id = $this->attachment($this->organisation, 'photo');
        foreach (['agent', 'admin', 'owner'] as $role) {
            $this->signedIn($role, true);
            $this->get($this->address($id))->assertForbidden();
        }
        $this->actingAs(tap(User::factory()->create(), fn (User $user) => $user->forceFill(['is_super_admin' => true])->saveOrFail()));
        $this->get($this->address($id))->assertForbidden();
        $this->get($this->address($id + 1))->assertNotFound();
    }

    public function test_a_member_without_the_permission_is_refused(): void
    {
        Gate::policy(MessageAttachment::class, AllowAttachmentsForTests::class);
        $id = $this->attachment($this->organisation, 'photo');
        $this->signedIn('admin', false);
        $this->get($this->address($id))->assertForbidden();
    }

    public function test_a_stranger_gets_the_login_page_and_another_member_nothing(): void
    {
        $id = $this->attachment($this->organisation, 'photo');
        $this->get($this->address($id))->assertRedirect('/admin/login');

        Gate::policy(MessageAttachment::class, AllowAttachmentsForTests::class);
        $other = User::factory()->create();
        $this->addMember($this->tenant('leakage-two'), $other);
        $this->setRolePermission($this->tenant('leakage-two'), 'agent', $this->probeKey(), true);
        $this->actingAs($other);
        $this->get($this->address($id))->assertNotFound();
        $this->get($this->address($id, 'leakage-two'))->assertNotFound();
    }

    public static function notStored(): array
    {
        return array_map(fn (string $state) => [$state], ['pending', 'failed', 'rejected', 'expired', 'purged']);
    }

    #[DataProvider('notStored')]
    public function test_only_a_stored_file_is_given(string $state): void
    {
        $this->allowed();
        $id = $this->attachment($this->organisation, 'photo', ['download_state' => $state]);
        $this->get($this->address($id))->assertNotFound();
    }

    /** The row is ours and its key is wrong. The file of the other organisation is there, and stays there. */
    public function test_a_wrong_key_in_our_own_row_opens_nothing(): void
    {
        $this->allowed();
        $second = $this->tenant('leakage-two');
        $theirs = $this->mediaKey($second, 'leak probe');
        $ours = $this->mediaKey($this->organisation, 'leak probe');
        Storage::disk('media')->put($theirs, 'leak probe');
        Storage::disk('media')->put($ours, 'ours');
        Storage::disk('media')->put('secret', 'leak probe');
        $hash = basename($ours);
        $number = $this->organisation->id;
        $wrong = [
            $theirs, "tenants/{$number}/media/../../{$second->id}/media/".substr($hash, 0, 2)."/{$hash}", "/{$ours}", "{$ours}\n",
            strtoupper($ours), substr($ours, 0, -1), "tenants/{$number}/media/00/{$hash}", 'secret', '/etc/passwd', '', null,
        ];
        foreach ($wrong as $key) {
            $id = $this->attachment($this->organisation, null, ['storage_key' => $key]);
            $this->get($this->address($id))->assertNotFound();
        }
        $id = $this->attachment($this->organisation, null, ['storage_key' => $ours]);
        $this->assertSame('ours', $this->get($this->address($id))->assertOk()->streamedContent());
    }

    public function test_a_missing_file_and_a_broken_number_are_not_found(): void
    {
        $this->allowed();
        $this->get($this->address($this->attachment($this->organisation, null)))->assertNotFound();
        foreach (['0', '999999999999999999', '9999999999999999999999', 'x', '1x', '-1', '%2e%2e'] as $number) {
            $this->get($this->address($number))->assertNotFound();
        }
    }
}
