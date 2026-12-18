<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\User;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Hash;

/**
 * Bearer-token authentication (Module 7).
 *
 * Tokens are personal access tokens with the 'api' ability; the plaintext
 * token is returned exactly once at login. No registration endpoint exists:
 * users and operators are provisioned through `php artisan watchtower:user`.
 */
class AuthController extends Controller
{
    /** Hash checked when no user matches, to keep response timing flat. */
    private const DUMMY_HASH = '$2y$10$92IXUNpkjO0rOQ5byMi.Ye4oKoEa3Ro9llC/.og/at2.uheWG/igi';

    public function login(Request $request)
    {
        $data = $request->validate([
            'email' => ['required', 'email', 'max:254'],
            'password' => ['required', 'string', 'max:256'],
        ]);

        $user = User::query()->where('email', $data['email'])->first();
        $valid = Hash::check($data['password'], $user?->password ?? self::DUMMY_HASH);
        if (! $user || ! $valid) {
            abort(401, 'Invalid credentials.');
        }

        $token = $user->createToken('api', ['api']);

        return response()->json([
            'data' => [
                'token' => $token->plainTextToken,
                'token_type' => 'Bearer',
                'user' => $this->userPayload($user),
            ],
        ]);
    }

    public function logout(Request $request)
    {
        $token = $request->user()->currentAccessToken();
        if ($token !== null && method_exists($token, 'delete')) {
            $token->delete();
        }

        return response()->json(['data' => ['message' => 'Signed out.']]);
    }

    public function me(Request $request)
    {
        return response()->json(['data' => $this->userPayload($request->user())]);
    }

    /** @return array<string, mixed> */
    private function userPayload(User $user): array
    {
        return [
            'id' => (string) $user->getAuthIdentifier(),
            'name' => (string) ($user->name ?? ''),
            'email' => (string) ($user->email ?? ''),
            'system_role' => $user->isOperator() ? 'operator' : null,
            'programs' => $user->programGrants(),
        ];
    }
}
