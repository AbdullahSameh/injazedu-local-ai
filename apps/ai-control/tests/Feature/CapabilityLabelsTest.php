<?php

namespace Tests\Feature;

use App\Models\Capability;
use App\Models\Feature;
use App\Models\TenantRole;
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

    /** PF-M3.1 (T910): the group names, the starting roles' names and the features' labels come from the database too. */
    public function test_group_labels_starting_role_names_and_feature_labels_have_arabic(): void
    {
        $arabic = json_decode(file_get_contents(lang_path('ar.json')), true, flags: JSON_THROW_ON_ERROR);
        $names = [
            ...Capability::where('registered_by', '!=', 'test-seed')->pluck('group_label')->all(),
            ...TenantRole::whereNotNull('template')->pluck('name')->all(),
            ...Feature::pluck('label')->all(),
        ];
        $this->assertNotEmpty($names);
        foreach (array_unique($names) as $name) {
            $this->assertArrayHasKey($name, $arabic, $name);
            $this->assertNotSame('', trim($arabic[$name]), $name);
        }
    }
}
