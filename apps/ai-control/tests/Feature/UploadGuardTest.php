<?php

namespace Tests\Feature;

use App\Models\User;
use App\Support\UploadRoom;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Storage;
use Illuminate\Testing\TestResponse;
use Livewire\Features\SupportFileUploads\FileUploadConfiguration;
use Livewire\Features\SupportFileUploads\GenerateSignedUploadUrl;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M2 T1601 (specs/023 contracts/sending.md U1): Livewire's address takes 100 MB, and the signature it asks for is given out by every
 * page, the sign-in page too. Only somebody who manages channels gets a file through.
 *
 * Amended by CM-M3 (2027-01-02), T1742, 024 contracts/files.md U1: whoever may reply uploads too.
 */
class UploadGuardTest extends TestCase
{
    use DatabaseTransactions;
    use SignsIn;

    protected function setUp(): void
    {
        parent::setUp();
        Storage::fake('uploads');
        FileUploadConfiguration::storage()->deleteDirectory(FileUploadConfiguration::path());
    }

    private function upload(?User $who, ?string $address = null): TestResponse
    {
        if ($who !== null) {
            $this->actingAs($who);
        }

        return $this->post($address ?? app(GenerateSignedUploadUrl::class)->forLocal(), ['files' => [UploadedFile::fake()->create('a.pdf', 2)]]);
    }

    /** @return list<string> */
    private function kept(): array
    {
        return FileUploadConfiguration::storage()->allFiles(FileUploadConfiguration::path());
    }

    public function test_only_who_replies_or_manages_channels_uploads(): void
    {
        $tenant = $this->tenant('leakage-two');
        $this->addMember($this->tenant(), $moderator = User::factory()->create(), 'telegram_moderator');
        $reader = $this->signInWith(['inbox.view', 'inbox.assign', 'inbox.marked_documents', 'inbox.manage'], $tenant);
        [$agent, $manager] = [$this->signInWith(['inbox.reply'], $tenant), $this->signInWith(['channels.manage'], $tenant)];
        auth()->logout();
        foreach ([null, User::factory()->create(), $moderator, $reader] as $who) {
            $this->upload($who)->assertForbidden();
        }
        $this->upload($manager, route('livewire.upload-file'))->assertUnauthorized();
        $this->assertSame([], $this->kept());
        foreach ([$agent, $manager] as $times => $who) {
            $this->assertCount(1, $this->upload($who)->assertOk()->json('paths'));
            $this->assertCount(2 * ($times + 1), $this->kept(), 'the file, and what Livewire notes beside it');
        }
    }

    public function test_a_full_disk_is_said_beside_the_field(): void
    {
        $this->app->instance(UploadRoom::class, new UploadRoom(PHP_INT_MAX));
        $manager = User::factory()->create();
        $this->addMember($this->tenant('leakage-two'), $manager, 'admin');
        $this->upload($manager)->assertUnprocessable()->assertExactJson(['errors' => ['files.0' => ['There is no room for files at the moment. Tell the operator.']]]);
        $this->assertSame([], $this->kept());
    }

    /** `ai-media` removes every day what is two days old in a folder of this disk (`LocalUploads.tidy`). */
    public function test_what_is_left_behind_is_tidied(): void
    {
        $this->assertSame('uploads', config('livewire.temporary_file_upload.disk'));
        $this->assertStringNotContainsString('/', FileUploadConfiguration::directory());
        $this->assertContains('throttle:20,1', FileUploadConfiguration::middleware());
    }
}
