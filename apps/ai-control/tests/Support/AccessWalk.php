<?php

namespace Tests\Support;

use Filament\Facades\Filament;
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

    /** @return array<string, string> path => source of every file in app/Filament */
    public static function filamentSources(): array
    {
        $sources = [];
        $iterator = new \RecursiveIteratorIterator(new \RecursiveDirectoryIterator(app_path('Filament')));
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
        $root ??= app_path('Filament');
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
