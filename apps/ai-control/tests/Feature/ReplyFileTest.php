<?php

namespace Tests\Feature;

use App\Support\ReplyFile;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\TestCase;

/**
 * CM-M2 T1550 (FR-1537; specs/023 contracts/sending.md U3): the panel and the service that uploads allow the same files. Both read the
 * cases of `tests/fixtures/meta/reply_files.json`.
 */
class ReplyFileTest extends TestCase
{
    /** @return array<string, array{array<string, mixed>}> */
    public static function cases(): array
    {
        $cases = json_decode(file_get_contents(__DIR__.'/../../../ai-api/tests/fixtures/meta/reply_files.json'), true, flags: JSON_THROW_ON_ERROR);

        return array_map(fn (array $case): array => [$case], array_column($cases, null, 'name'));
    }

    #[DataProvider('cases')]
    public function test_the_same_answers_as_the_worker(array $case): void
    {
        $content = $this->stream(hex2bin($case['starts']));
        $size = $case['size'] ?? strlen(hex2bin($case['starts']));
        $this->assertSame($case['allowed'], ReplyFile::isAllowed($case['mime_type'], $case['file'], $size, $content));
        if ($case['allowed']) {
            $this->assertSame($case['mime_type'], ReplyFile::typeOf($case['file']));
        }
    }

    /** A letter can stand on both sides of a megabyte. */
    public function test_a_long_text(): void
    {
        $long = 'a'.str_repeat('ص', 1024 * 1024);
        $this->assertTrue(ReplyFile::isAllowed('text/plain', 'a.txt', strlen($long), $this->stream($long)));
        $this->assertFalse(ReplyFile::isAllowed('text/plain', 'a.txt', strlen($long) + 1, $this->stream($long."\xd8")));
        $this->assertFalse(ReplyFile::isAllowed('text/plain', 'a.txt', strlen($long) + 1, $this->stream($long."\0")));
        $this->assertTrue(ReplyFile::isAllowed('text/plain', 'a.txt', 2 ** 20 + 1, $this->stream(str_repeat('a', 2 ** 20 - 2).'😀a')));
    }

    /** @return resource */
    private function stream(string $content)
    {
        $stream = fopen('php://memory', 'w+b');
        fwrite($stream, $content);
        rewind($stream);

        return $stream;
    }
}
