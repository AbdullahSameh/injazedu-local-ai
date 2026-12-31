<?php

namespace Tests\Feature;

use App\Support\MetaWords;
use App\Support\ReplyResult;
use Tests\TestCase;

/**
 * CM-M2 T1550 (FR-1541; specs/023 contracts/channels-panel.md W3, W4): every error that Meta can give for a message has a sentence, by the
 * worker's own table (`tests/fixtures/meta/meanings.json`, which `test_whatsapp_errors.py` holds to it).
 */
class MetaWordsTest extends TestCase
{
    /** @return array<string, list<int>> */
    private function meanings(): array
    {
        return json_decode(file_get_contents(base_path('../ai-api/tests/fixtures/meta/meanings.json')), true, flags: JSON_THROW_ON_ERROR);
    }

    public function test_every_code_of_metas_has_the_sentence_of_its_meaning(): void
    {
        $own = [
            'window' => ReplyResult::RULES['WINDOW'],
            // Only waited for, or never final: they do not end as a refusal, so the general sentence is enough.
            'pair' => null, 'too_fast' => null, 'limit' => null, 'unknown' => null,
        ];
        foreach ($this->meanings() as $meaning => $codes) {
            foreach ($codes as $code) {
                $said = MetaWords::refused((string) $code);
                $sentence = array_key_exists($meaning, $own) ? $own[$meaning] : MetaWords::REFUSED[(string) $code] ?? MetaWords::REFUSED[$meaning];
                $this->assertSame($sentence ?? "WhatsApp refused the message (\u{2068}{$code}\u{2069}).", $said, "{$meaning}: {$code}");
            }
        }
    }

    public function test_our_own_codes_and_unknown_ones(): void
    {
        foreach (['no_connection', 'no_answer', 'no_id', 'timeout', 'error'] as $code) {
            $this->assertSame(MetaWords::REFUSED['temporary'], MetaWords::refused($code));
        }
        $this->assertSame(MetaWords::found('no_secret'), MetaWords::refused('no_secret'));
        $this->assertStringContainsString('999999', MetaWords::refused('999999'));
        foreach (array_keys(ReplyResult::RULES) as $rule) {
            $this->assertSame(ReplyResult::RULES[$rule], ReplyResult::rule($rule));
        }
    }
}
