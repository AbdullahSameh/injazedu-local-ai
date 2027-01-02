<?php

namespace Tests\Feature;

use App\Models\Tenant;
use App\Models\User;
use App\Services\FeatureService;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Storage;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\Feature\Concerns\SeedsAttachments;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/**
 * PF-M4a (FR-1320, FR-1321, SC-1309; specs/021 contracts/media-store.md R): who gets a customer's file, and how it
 * comes. The other organisation's file by its number is in `LeakageApplicationTest`.
 *
 * Amended by CM-M3 (2027-01-02), T1740, 024 contracts/files.md V2, R2–R5: whoever sees the inbox gets the file, and its type and its
 * ending are what its first bytes say. Before, nobody got it, and the announced type gave the ending. Marked files are in `MarkedDocumentsTest`.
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
        $this->inbox(true);
    }

    private function inbox(bool $isOn): void
    {
        foreach ([$this->organisation, $this->tenant('leakage-two')] as $organisation) {
            app(FeatureService::class)->switchOrganisation($this->superAdmin(), $organisation, 'inbox', $isOn);
        }
    }

    private function superAdmin(): User
    {
        return tap(User::factory()->create(), fn (User $user) => $user->forceFill(['is_super_admin' => true])->saveOrFail());
    }

    private function signedIn(string $role = 'agent', bool $allowed = true): void
    {
        $user = User::factory()->create();
        $this->addMember($this->organisation, $user, $role);
        $this->setRolePermission($this->organisation, $role, 'inbox.view', $allowed);
        $this->actingAs($user);
    }

    private function address(int|string $id, string $organisation = 'injazedu'): string
    {
        return "/admin/{$organisation}/attachments/{$id}";
    }

    public function test_the_file_comes_as_a_download_with_every_header(): void
    {
        $this->signedIn();
        $content = "\xFF\xD8\xFF".str_repeat('photo', 100_000);
        $id = $this->attachment($this->organisation, $content);

        $response = $this->get($this->address($id))->assertOk();
        $this->assertSame($content, $response->streamedContent());
        $response->assertHeader('Content-Disposition', "attachment; filename=attachment-{$id}.jpg");
        $response->assertHeader('Content-Type', 'image/jpeg');
        $response->assertHeader('X-Content-Type-Options', 'nosniff');
        $response->assertHeader('Content-Security-Policy', "sandbox; default-src 'none'");
        $response->assertHeader('Cache-Control', 'no-store, private');
        $response->assertHeader('Content-Length', (string) strlen($content));
    }

    /** @return array<string, array{string, string, string}> what the file begins with, and the type and the ending of the answer */
    public static function contents(): array
    {
        $unknown = ['application/octet-stream', 'bin'];

        return [
            'JPEG' => ["\xFF\xD8\xFF\xE0", 'image/jpeg', 'jpg'],
            'PNG' => ["\x89PNG\r\n\x1A\n", 'image/png', 'png'],
            'WebP' => ["RIFF\x24\x00\x00\x00WEBPVP8 ", 'image/webp', 'webp'],
            'a voice message' => ["OggS\x00\x02", 'audio/ogg', 'ogg'],
            'MP3 with a title' => ["ID3\x04\x00", 'audio/mpeg', 'mp3'],
            'MP3' => ["\xFF\xFB\x90\x64", 'audio/mpeg', 'mp3'],
            'AAC' => ["\xFF\xF1\x50\x80", 'audio/aac', 'aac'],
            'MP4 audio' => ["\x00\x00\x00\x20ftypM4A ", 'audio/mp4', 'm4a'],
            'MP4 video' => ["\x00\x00\x00\x18ftypmp42", 'video/mp4', 'mp4'],
            // SC-1606. None of these is ever shown, whatever it is called.
            'SVG' => ['<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>', ...$unknown],
            'SVG with its first line' => ['<?xml version="1.0"?><svg onload="alert(1)"/>', ...$unknown],
            'a web page' => ['<!DOCTYPE html><script>alert(1)</script>', ...$unknown],
            'a script' => ['alert(1)//', ...$unknown],
            'PDF' => ["%PDF-1.7\n", 'application/octet-stream', 'pdf'],
            'a program' => ["MZ\x90\x00", ...$unknown],
            'a picture inside RIFF that is none' => ["RIFF\x24\x00\x00\x00WAVEfmt ", ...$unknown],
            'a picture of an iPhone, which has the form of MP4' => ["\x00\x00\x00\x18ftypheic", ...$unknown],
            'one byte' => ["\xFF", ...$unknown],
        ];
    }

    /** V2, N2: every file here is announced as a picture, in its type and, where it has one, in its name. */
    #[DataProvider('contents')]
    public function test_a_file_is_what_its_first_bytes_say(string $content, string $type, string $ending): void
    {
        $this->signedIn();
        $id = $this->attachment($this->organisation, $content, ['mime_type' => 'image/png', 'file_name' => null]);

        $this->get($this->address($id).'?type=text/html', ['Accept' => 'text/html'])->assertOk()
            ->assertHeader('Content-Type', $type)
            ->assertHeader('Content-Disposition', "attachment; filename=attachment-{$id}.{$ending}")
            ->assertHeader('X-Content-Type-Options', 'nosniff');
    }

    /** R2. */
    public function test_who_sees_the_inbox_gets_the_file(): void
    {
        $id = $this->attachment($this->organisation, 'photo');
        foreach (['agent', 'admin'] as $role) {
            $this->signedIn($role);
            $this->get($this->address($id))->assertOk();
        }
        $this->actingAs($this->superAdmin());
        $this->get($this->address($id))->assertOk();
        $this->get($this->address($id + 1))->assertNotFound();

        $this->inbox(false);
        $this->get($this->address($id))->assertForbidden();
        $this->signedIn('admin');
        $this->get($this->address($id))->assertForbidden();
    }

    public function test_a_member_without_the_permission_is_refused(): void
    {
        $id = $this->attachment($this->organisation, 'photo');
        $this->signedIn('admin', false);
        $this->get($this->address($id))->assertForbidden();
    }

    /** R5: a player asks for a part (F180). */
    public function test_a_part_of_a_file(): void
    {
        $this->signedIn();
        $id = $this->attachment($this->organisation, 'OggS and the rest');

        $response = $this->get($this->address($id), ['Range' => 'bytes=5-7'])->assertStatus(206)->assertHeader('Content-Range', 'bytes 5-7/17');
        $this->assertSame('and', $response->streamedContent());
    }

    public function test_a_stranger_gets_the_login_page_and_another_member_nothing(): void
    {
        $id = $this->attachment($this->organisation, 'photo');
        $this->get($this->address($id))->assertRedirect('/admin/login');

        $other = User::factory()->create();
        $this->addMember($this->tenant('leakage-two'), $other);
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
        $this->signedIn();
        $id = $this->attachment($this->organisation, 'photo', ['download_state' => $state]);
        $this->get($this->address($id))->assertNotFound();
    }

    /** The row is ours and its key is wrong. The file of the other organisation is there, and stays there. */
    public function test_a_wrong_key_in_our_own_row_opens_nothing(): void
    {
        $this->signedIn();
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
        $this->signedIn();
        $this->get($this->address($this->attachment($this->organisation, null)))->assertNotFound();
        foreach (['0', '999999999999999999', '9999999999999999999999', 'x', '1x', '-1', '%2e%2e'] as $number) {
            $this->get($this->address($number))->assertNotFound();
        }
    }
}
