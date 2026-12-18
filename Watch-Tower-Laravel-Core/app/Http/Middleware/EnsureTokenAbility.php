<?php

namespace App\Http\Middleware;

use Closure;
use Illuminate\Http\Request;
use Symfony\Component\HttpFoundation\Response;

/**
 * Verifies the Sanctum token carries a required ability in addition to the
 * grant/role check performed by ProgramAccess. Session-style transient
 * tokens (tests, stateful sessions) carry no abilities and are allowed;
 * every persistent token minted by /auth/login has the 'api' ability.
 *
 * Deliberately fails closed for tokens that exist but lack the ability.
 */
class EnsureTokenAbility
{
    public function handle(Request $request, Closure $next, string ...$abilities): Response
    {
        $user = $request->user();
        if ($user === null) {
            abort(401, 'Unauthenticated.');
        }

        $token = method_exists($user, 'currentAccessToken') ? $user->currentAccessToken() : null;

        // TransientToken (actingAs / stateful session) has no abilities
        // attribute; persistent PersonalAccessToken always does.
        if ($token !== null && isset($token->abilities)) {
            $granted = is_array($token->abilities) ? $token->abilities : [];
            foreach ($abilities as $ability) {
                if (! in_array($ability, $granted, true)) {
                    abort(403, 'Token does not carry the required ability.');
                }
            }
        }

        return $next($request);
    }
}
