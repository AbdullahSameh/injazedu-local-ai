<?php

namespace Tests\Support;

use Filament\Facades\Filament;
use Livewire\Component;
use ReflectionClass;
use ReflectionMethod;

/**
 * Reads the real panel and compares it with AccessMap (PF-M3.1 T927, D-PF-71). Every method takes its input, so a test
 * can hand it a planted page, action or method and see it named.
 */
final class AccessWalk
{
    /** @return list<class-string> every page, resource page and relation manager of the admin panel */
    public static function panelClasses(): array
    {
        $panel = Filament::getPanel('admin');
        $classes = array_values($panel->getPages());
        foreach ($panel->getResources() as $resource) {
            foreach ($resource::getPages() as $page) {
                $classes[] = $page->getPage();
            }
            foreach ($resource::getRelations() as $relation) {
                $classes[] = $relation;
            }
        }

        return array_values(array_unique($classes));
    }

    /**
     * The parts of pages (CM-M3 F183): every Livewire component of ours that the panel does not list as a page, in whatever folder it
     * stands. The panel asks a page for its permission at each call, and a part only whether somebody is signed in. The pages of the
     * sign-in are left out, because they work before there is a person (X3).
     *
     * @return list<class-string>
     */
    public static function partClasses(?string $root = null, string $namespace = 'App'): array
    {
        $root ??= app_path();
        $classes = array_map(
            fn (string $path): string => $namespace.str_replace(['/', '.php'], ['\\', ''], substr($path, strlen($root))),
            array_keys(self::sources($root)),
        );
        $parts = array_filter($classes, fn (string $class): bool => is_subclass_of($class, Component::class)
            && ! (new ReflectionClass($class))->isAbstract() && ! str_starts_with($class, 'App\\Filament\\Auth\\'));

        return array_values(array_diff($parts, self::panelClasses()));
    }

    /**
     * @param  list<class-string>  $classes
     * @return list<string> the same two findings for the parts
     */
    public static function partFindings(array $classes): array
    {
        return [
            ...array_map(fn (string $class): string => "part not in the access list: {$class}", array_values(array_diff($classes, array_keys(AccessMap::PARTS)))),
            ...array_map(fn (string $class): string => "listed part no longer exists: {$class}", array_values(array_diff(array_keys(AccessMap::PARTS), $classes))),
        ];
    }

    /**
     * @param  list<class-string>  $classes
     * @return list<string> classes missing from the list, then classes in the list that no longer exist
     */
    public static function pageFindings(array $classes): array
    {
        $found = [];
        foreach (array_diff($classes, array_keys(AccessMap::PAGES)) as $class) {
            $found[] = "page not in the access list: {$class}";
        }
        foreach (array_diff(array_keys(AccessMap::PAGES), $classes) as $class) {
            $found[] = "listed page no longer exists: {$class}";
        }

        return $found;
    }

    /**
     * Named custom actions found in source: `Action::make('name')`, and the first argument of `TeamMembershipActions::add`.
     *
     * @param  array<string, string>  $sources path => PHP source
     * @return list<string>
     */
    public static function actionFindings(array $sources): array
    {
        $names = [];
        foreach ($sources as $source) {
            preg_match_all("/\\bAction::make\\('([A-Za-z_]+)'\\)/", $source, $plain);
            preg_match_all("/TeamMembershipActions::add\\(\\s*'([A-Za-z_]+)'/", $source, $team);
            $names = [...$names, ...$plain[1], ...$team[1]];
        }
        $names = array_values(array_unique($names));
        $found = [];
        foreach (array_diff($names, array_keys(AccessMap::ACTIONS)) as $name) {
            $found[] = "action not in the access list: {$name}";
        }
        foreach (array_diff(array_keys(AccessMap::ACTIONS), $names) as $name) {
            $found[] = "listed action no longer exists: {$name}";
        }

        return $found;
    }

    /** @return array<string, string> path => source of every PHP file in app */
    public static function sources(?string $root = null): array
    {
        $sources = [];
        $iterator = new \RecursiveIteratorIterator(new \RecursiveDirectoryIterator($root ?? app_path()));
        foreach ($iterator as $file) {
            if ($file->isFile() && $file->getExtension() === 'php') {
                $sources[$file->getPathname()] = file_get_contents($file->getPathname());
            }
        }

        return $sources;
    }

    /**
     * Public, non-static methods declared in our own files, which a browser can call on a Livewire component.
     *
     * @param  list<class-string>  $classes
     * @return list<string> "Class::method" for each one the list does not hold, and each listed one that is gone
     */
    public static function methodFindings(array $classes, ?string $root = null): array
    {
        $root ??= app_path();
        $found = [];
        foreach ($classes as $class) {
            $declared = [];
            foreach ((new ReflectionClass($class))->getMethods(ReflectionMethod::IS_PUBLIC) as $method) {
                if ($method->isStatic() || ! str_starts_with((string) $method->getFileName(), $root)) {
                    continue;
                }
                $declared[] = $method->getName();
            }
            $listed = AccessMap::METHODS[$class] ?? [];
            foreach (array_diff($declared, $listed) as $name) {
                $found[] = "public method not in the access list: {$class}::{$name}";
            }
            foreach (array_diff($listed, $declared) as $name) {
                $found[] = "listed method no longer exists: {$class}::{$name}";
            }
        }

        return $found;
    }
}
