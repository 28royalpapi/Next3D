using System;
using System.Threading;
using System.Threading.Tasks;
using NextAI.DotNetWorkspace;

namespace NextAI.Desktop;

/// <summary>
/// Desktop UI facade over the shared per-user Runtime Host.
/// The model process is no longer owned by the desktop window; native host
/// panels and BIMCraft share the same supervisor and model process.
/// </summary>
public sealed class NextAIRuntimeService : IDisposable
{
    public string State { get; private set; } = "not_started";
    public string Message { get; private set; } = "Local model has not been checked.";

    public async Task<bool> EnsureReadyAsync(CancellationToken token = default)
    {
        try
        {
            token.ThrowIfCancellationRequested();
            State = "starting";
            Message = "Starting the local NextAI model when required…";
            await NextAIRuntimeBootstrap.EnsureReadyAsync().ConfigureAwait(false);
            token.ThrowIfCancellationRequested();
            State = "ready";
            Message = "NextAI is ready. The local model is shared by all connected host applications.";
            return true;
        }
        catch (Exception ex)
        {
            State = "failed";
            Message = ex.Message;
            return false;
        }
    }

    /// <summary>The supervisor outlives this window and stops the model after CAD/BIM idle.</summary>
    public void Dispose() { }
}
