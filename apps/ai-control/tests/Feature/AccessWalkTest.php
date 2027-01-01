<?php

namespace Tests\Feature;

use App\Models\Capability;
use App\Support\Permission;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Gate;
use Tests\Support\AccessMap;
use Tests\Support\AccessWalk;
use Tests\Support\Planted\PlantedPage;
use Tests\Support\Planted\PlantedPart;
use Tests\TestCase;

/**
 * PF-M3.1 T927 (SC-903, D-PF-71; X2, X3). The access table is a PHP list, and the panel must equal it: every page,
 * resource page and relation manager, every custom action, and every public method of our page classes. Anything
 * missing, or listed and gone, fails and is named. A planted page, action and method prove that it does.
 * Amended by CM-M3 (2027-01-01), F183: the parts of pages are walked too, and actions and methods in the whole of `app/`.
 */
class AccessWalkTest extends TestCase
{
    use DatabaseTransactions;

    public function test_the_panel_equals_the_list(): void
    {
        $this->assertSame([], AccessWalk::pageFindings(AccessWalk::panelClasses()));
        $this->assertSame([], AccessWalk::partFindings($parts = AccessWalk::partClasses()));
        $this->assertSame([], AccessWalk::actionFindings(AccessWalk::sources()));
        $this->assertSame([], AccessWalk::methodFindings([...array_keys(AccessMap::PAGES), ...$parts]));
    }

    public function test_every_permission_in_the_list_is_real_or_the_platform_mark(): void
    {
        $real = Permission::keys();
        $used = [
            ...array_filter(array_values(AccessMap::PAGES)),
            ...array_values(AccessMap::PARTS),
            ...array_values(AccessMap::SCREENS),
            ...array_filter(array_values(AccessMap::ACTIONS)), // null is a sign-in step, open to the public (X3)
        ];
        foreach (array_unique($used) as $permission) {
            $this->assertTrue(
                $permission === AccessMap::PLATFORM || in_array($permission, $real, true),
                "{$permission} is not a permission.",
            );
        }
    }

    public function test_a_planted_page_is_named(): void
    {
        $findings = AccessWalk::pageFindings([...AccessWalk::panelClasses(), PlantedPage::class]);

        $this->assertSame(['page not in the access list: '.PlantedPage::class], $findings);
    }

    /** CM-M3 T1719. The walk finds it by itself: nobody has to register a part. */
    public function test_a_planted_part_is_named_with_its_method_and_its_action(): void
    {
        $planted = dirname(__DIR__).'/Support/Planted';
        $found = AccessWalk::partClasses($planted, 'Tests\\Support\\Planted');

        $this->assertEqualsCanonicalizing([PlantedPage::class, PlantedPart::class], $found);
        $this->assertSame(['part not in the access list: '.PlantedPart::class], AccessWalk::partFindings([...AccessWalk::partClasses(), PlantedPart::class]));
        $this->assertSame(['public method not in the access list: '.PlantedPart::class.'::openAction'], AccessWalk::methodFindings([PlantedPart::class], $planted));
        $this->assertSame(['action not in the access list: planted_in_a_part'], AccessWalk::actionFindings(AccessWalk::sources() + AccessWalk::sources($planted)));
    }

    public function test_a_planted_action_is_named(): void
    {
        $sources = AccessWalk::sources() + ['Planted.php' => "Action::make('planted_action')->action(fn () => null)"];

        $this->assertSame(['action not in the access list: planted_action'], AccessWalk::actionFindings($sources));
    }

    public function test_a_planted_public_method_is_named(): void
    {
        $findings = AccessWalk::methodFindings([PlantedPage::class], dirname(__DIR__).'/Support/Planted');

        $this->assertSame(['public method not in the access list: '.PlantedPage::class.'::exportEverything'], $findings);
    }

    public function test_a_listed_item_that_is_gone_fails_too(): void
    {
        $sources = array_map(
            fn (string $source): string => str_replace("Action::make('makeOwner')", 'Action::make($gone)', $source),
            AccessWalk::sources(),
        );

        $this->assertSame(['listed action no longer exists: makeOwner'], AccessWalk::actionFindings($sources));
    }

    public function test_every_resource_model_has_a_policy_with_the_methods_filament_asks_for(): void
    {
        $filament = \Filament\Facades\Filament::getPanel('admin');
        foreach ($filament->getResources() as $resource) {
            $policy = Gate::getPolicyFor($resource::getModel());
            $this->assertNotNull($policy, $resource::getModel().' has no policy.');
            foreach (['viewAny', 'view', 'create', 'update', 'delete', 'deleteAny', 'restore', 'forceDelete', 'reorder'] as $method) {
                $this->assertTrue(method_exists($policy, $method), $resource::getModel()." policy lacks {$method}().");
            }
        }
        $this->assertNotEmpty(Capability::query()->limit(1)->get());
    }
}
