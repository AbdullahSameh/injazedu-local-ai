<?php

namespace Tests\Feature;

use App\Models\Capability;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Tests\TestCase;

class CapabilityLabelsTest extends TestCase
{
    use DatabaseTransactions;

    public function test_every_registered_capability_has_an_arabic_label(): void
    {
        $arabic = json_decode(file_get_contents(lang_path('ar.json')), true, flags: JSON_THROW_ON_ERROR);
        $labels = Capability::where('registered_by', '!=', 'test-seed')->pluck('label');
        $this->assertNotEmpty($labels);
        foreach ($labels as $label) {
            $this->assertArrayHasKey($label, $arabic);
            $this->assertIsString($arabic[$label]);
            $this->assertNotSame('', trim($arabic[$label]), $label);
        }
    }
}
