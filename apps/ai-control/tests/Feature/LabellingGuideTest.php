<?php

namespace Tests\Feature;

use App\Support\LabellingGuide;
use Tests\TestCase;

/**
 * DE-M1a T1127 (FR-1119, FR-1135; contracts/labelling.md Q3, Q4). Labels made under two texts are not one measurement, so a
 * changed text needs a new version: this test fails until both change together.
 */
class LabellingGuideTest extends TestCase
{
    private const PINNED = [1 => 'd2fe9c146b28884f70f2f0e3acba44329fcf56db4470a82cf728d493fc9d0c98'];

    public function test_the_text_and_the_version_change_together(): void
    {
        $texts = LabellingGuide::texts();
        $this->assertSame(array_key_last(self::PINNED), LabellingGuide::VERSION);
        $this->assertSame(self::PINNED[LabellingGuide::VERSION], hash('sha256', $texts['en']."\n".$texts['ar']));
    }

    public function test_the_page_and_the_runbook_say_the_same(): void
    {
        $path = base_path('../../docs/runbooks/labelling-guide.md');
        if (! is_file($path)) {
            $this->markTestSkipped('The runbook is not part of the image.');
        }
        $document = file_get_contents($path);
        $this->assertStringContainsString('**Version '.LabellingGuide::VERSION.',', $document);
        foreach (LabellingGuide::texts() as $text) {
            $this->assertStringContainsString($text, $document);
        }
    }

    public function test_each_language_has_the_five_sections_and_the_same_number_of_examples(): void
    {
        foreach (['en', 'ar'] as $locale) {
            app()->setLocale($locale);
            $html = (string) LabellingGuide::html();
            $this->assertSame(5, substr_count($html, '<h3>'), $locale);
            $this->assertSame(13, substr_count($html, '<tr>'), $locale);
            $this->assertStringContainsString('متى يبدأ التسجيل في الدفعة الجديدة؟', $html);
        }
    }

    public function test_the_meaning_of_harm_is_section_four_alone(): void
    {
        foreach (['en' => ['payment or a refund', 'What you do'], 'ar' => ['دفع أو استرجاع مبلغ', 'المطلوب منك']] as $locale => [$inside, $outside]) {
            app()->setLocale($locale);
            $harm = (string) LabellingGuide::harm();
            $this->assertStringContainsString($inside, $harm);
            $this->assertStringNotContainsString($outside, $harm);
            $this->assertStringNotContainsString('<h3>', $harm);
            $this->assertSame(6, substr_count($harm, '<li>'));
        }
    }
}
