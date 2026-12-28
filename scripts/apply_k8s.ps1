<#
.SYNOPSIS
Deploys Cortex CI/CD manifests to the local Kubernetes cluster.
.DESCRIPTION
This script applies the RBAC roles and Deployments for Cortex in Minikube/Docker Desktop.
#>

param(
    [string]$Namespace = "cortex-system"
)

$ErrorActionPreference = "Stop"
$K8sDir = Join-Path $PSScriptRoot "..\kubernetes"

Write-Host "Applying Cortex CI/CD Kubernetes manifests to namespace '$Namespace'..." -ForegroundColor Cyan

# Check if kubectl is installed
if (!(Get-Command "kubectl" -ErrorAction SilentlyContinue)) {
    Write-Host "Error: kubectl is not installed or not in PATH." -ForegroundColor Red
    exit 1
}

# Apply Namespace first
Write-Host "Applying Namespace..." -ForegroundColor Yellow
kubectl apply -f (Join-Path $K8sDir "namespace.yaml")

# Apply RBAC (so the Cortex healer has scoped permissions in the namespace)
Write-Host "Applying RBAC..." -ForegroundColor Yellow
kubectl apply -f (Join-Path $K8sDir "healing-rbac.yaml")

# Apply Deployment, Service, HPA, and Ingress
Write-Host "Applying Deployment, Service, HPA, and Ingress..." -ForegroundColor Yellow
kubectl apply -f (Join-Path $K8sDir "deployment.yaml")
kubectl apply -f (Join-Path $K8sDir "service.yaml")
kubectl apply -f (Join-Path $K8sDir "hpa.yaml")
kubectl apply -f (Join-Path $K8sDir "ingress.yaml")

Write-Host "Deployment successful! Checking status:" -ForegroundColor Green
kubectl get pods -n $Namespace
